package supervisor

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func testLocalAgent(endpoint string) ResolvedAgentSpec {
	return ResolvedAgentSpec{AgentSpec: AgentSpec{
		ID: "qwen-planner", Role: "SUPERVISOR_PLANNER", ProviderID: "local-llama-cpp",
		ModelID: "Qwen3.8-27B-Q4_K_M", ModelIdentity: "qwen3-8-27b-q4-k-m",
		ProviderClass: "LOCAL", Transport: "LOCAL_OPENAI_COMPAT", AutomaticInvocation: true,
		Endpoint: endpoint, TimeoutSeconds: 5,
		EvidenceRefs: []string{"executor-result.json", "automated-test-results.json"},
	}}
}

func testBinding(agent ResolvedAgentSpec) ReceiptBinding {
	return makeReceiptBinding("JOB-TEST-001", agent.ID, agent.ProviderID, agent.ModelID, agent.Role, strings.Repeat("A", 64), strings.Repeat("B", 64))
}

func validTestReceipt(agent ResolvedAgentSpec, binding ReceiptBinding) AgentReceipt {
	return AgentReceipt{
		SchemaVersion: AgentReceiptSchema, JobID: binding.JobID, AgentID: agent.ID, ProviderID: agent.ProviderID, ModelID: agent.ModelID,
		Role: agent.Role, ContextSHA256: binding.ContextSHA256, PromptSHA256: binding.PromptSHA256, RequestID: binding.RequestID,
		Disposition: CouncilPass, Summary: "bounded read-only review passed", Findings: []ReviewFinding{},
		EvidenceRefs: []string{"executor-result.json", "automated-test-results.json"}, ReadOnly: true,
		FormalWriteAttempted: false, GeneratedAt: time.Unix(0, 0).UTC(),
	}
}

func writePrompt(t *testing.T, text string) (string, string) {
	t.Helper()
	dir := t.TempDir()
	path := filepath.Join(dir, "prompt.txt")
	if err := os.WriteFile(path, []byte(text), 0o600); err != nil {
		t.Fatal(err)
	}
	return path, dir
}

func modelCatalogOr(t *testing.T, next http.HandlerFunc) http.HandlerFunc {
	t.Helper()
	return func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/models" {
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write([]byte(`{"data":[{"id":"Qwen3.8-27B-Q4_K_M","status":{"value":"loaded"}}]}`))
			return
		}
		next(w, r)
	}
}

func TestLocalReceiptJSONSchemaAndStructuredContent(t *testing.T) {
	var sawSchema atomic.Bool
	var server *httptest.Server
	server = httptest.NewServer(modelCatalogOr(t, func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			t.Fatal(err)
		}
		format, _ := body["response_format"].(map[string]any)
		if format["type"] == "json_schema" {
			sawSchema.Store(true)
		}
		agent := testLocalAgent(server.URL + "/v1/chat/completions")
		binding := testBinding(agent)
		receipt := validTestReceipt(agent, binding)
		data, _ := json.Marshal(receipt)
		_ = json.NewEncoder(w).Encode(map[string]any{"model": agent.ModelID, "choices": []any{map[string]any{"finish_reason": "stop", "message": map[string]any{"content": string(data)}}}})
	}))
	defer server.Close()

	agent := testLocalAgent(server.URL + "/v1/chat/completions")
	binding := testBinding(agent)
	prompt, artifact := writePrompt(t, "review evidence")
	receipt, report, err := callLocalOpenAICompatible(agent, prompt, artifact, 1<<20, binding)
	if err != nil {
		t.Fatal(err)
	}
	if !sawSchema.Load() || !report.ReceiptQualified || !report.ModelAttested || report.AcceptedAttempt != 1 || receipt.AgentID != agent.ID {
		t.Fatalf("unexpected result: receipt=%+v report=%+v", receipt, report)
	}
	if report.Attempts[0].ParseStatus != "RECEIPT_ACCEPTED" || report.Attempts[0].CandidateObjects < 1 {
		t.Fatalf("missing structured diagnostics: %+v", report.Attempts[0])
	}
}

func TestLocalReceiptRetriesReasoningOnlyThenAccepts(t *testing.T) {
	var calls atomic.Int32
	var server *httptest.Server
	server = httptest.NewServer(modelCatalogOr(t, func(w http.ResponseWriter, r *http.Request) {
		call := calls.Add(1)
		if call == 1 {
			_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"finish_reason": "length", "message": map[string]any{"content": "", "reasoning_content": "internal reasoning only"}}}})
			return
		}
		agent := testLocalAgent(server.URL + "/v1/chat/completions")
		binding := testBinding(agent)
		data, _ := json.Marshal(validTestReceipt(agent, binding))
		_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"finish_reason": "stop", "message": map[string]any{"content": string(data)}}}})
	}))
	defer server.Close()

	agent := testLocalAgent(server.URL + "/v1/chat/completions")
	binding := testBinding(agent)
	prompt, artifact := writePrompt(t, "review evidence")
	_, report, err := callLocalOpenAICompatible(agent, prompt, artifact, 1<<20, binding)
	if err != nil {
		t.Fatal(err)
	}
	if report.AcceptedAttempt != 2 || len(report.Attempts) != 2 {
		t.Fatalf("unexpected retry report: %+v", report)
	}
	first := report.Attempts[0]
	if first.ParseStatus != "FINAL_CONTENT_EMPTY" || !first.ReasoningPresent || first.ReasoningBytes == 0 {
		t.Fatalf("reasoning-only response was not classified safely: %+v", first)
	}
}

func TestReceiptCandidateSelectionSkipsEchoedContext(t *testing.T) {
	agent := testLocalAgent("http://127.0.0.1:8080/v1/chat/completions")
	binding := testBinding(agent)
	receiptJSON, _ := json.Marshal(validTestReceipt(agent, binding))
	content := []byte(`Echoed context: {"job_id":"J","agent_id":"qwen-planner"}\nFinal: ` + string(receiptJSON))
	receipt, candidates, valid, err := selectValidAgentReceipt(content, agent, binding)
	if err != nil {
		t.Fatal(err)
	}
	if receipt.AgentID != agent.ID || candidates < 2 || valid != 1 {
		t.Fatalf("unexpected candidate selection: candidates=%d valid=%d receipt=%+v", candidates, valid, receipt)
	}
}

func TestReceiptCandidateSelectionRejectsMultipleValidReceipts(t *testing.T) {
	agent := testLocalAgent("http://127.0.0.1:8080/v1/chat/completions")
	binding := testBinding(agent)
	data, _ := json.Marshal(validTestReceipt(agent, binding))
	_, _, valid, err := selectValidAgentReceipt(append(append([]byte{}, data...), append([]byte("\n"), data...)...), agent, binding)
	if err == nil || valid != 2 || !strings.Contains(err.Error(), "multiple valid") {
		t.Fatalf("expected ambiguous valid receipts, got valid=%d err=%v", valid, err)
	}
}

func TestDecodeOpenAIContentParts(t *testing.T) {
	raw := json.RawMessage(`[{"type":"text","text":"{\"a\":"},{"type":"text","text":"1}"}]`)
	content, source, err := decodeOpenAIMessageContent(raw)
	if err != nil || source != "MESSAGE_CONTENT_PARTS" || string(content) != "{\"a\":\n1}" {
		t.Fatalf("unexpected parts decode: %q %s %v", content, source, err)
	}
}

func TestBalancedCandidatesIgnoreBracesInsideStrings(t *testing.T) {
	candidates, err := balancedJSONObjectCandidates([]byte(`prefix {"x":"{not-an-object}"} suffix`), 8)
	if err != nil || len(candidates) != 1 || string(candidates[0]) != `{"x":"{not-an-object}"}` {
		t.Fatalf("unexpected candidates: %q err=%v", candidates, err)
	}
}

func TestReceiptCandidateRequiresExactBindingModelAndTimestamp(t *testing.T) {
	agent := testLocalAgent("http://127.0.0.1:8080/v1/chat/completions")
	binding := testBinding(agent)
	badModel := validTestReceipt(agent, binding)
	badModel.ModelID = "other-model"
	data, _ := json.Marshal(badModel)
	if _, _, _, err := selectValidAgentReceipt(data, agent, binding); err == nil || !strings.Contains(err.Error(), "model identity") {
		t.Fatalf("wrong model identity was not rejected: %v", err)
	}
	badBinding := validTestReceipt(agent, binding)
	badBinding.RequestID = strings.Repeat("C", 64)
	data, _ = json.Marshal(badBinding)
	if _, _, _, err := selectValidAgentReceipt(data, agent, binding); err == nil || !strings.Contains(err.Error(), "cryptographically bound") {
		t.Fatalf("replayed receipt binding was not rejected: %v", err)
	}
	badTime := validTestReceipt(agent, binding)
	badTime.GeneratedAt = time.Now().UTC()
	data, _ = json.Marshal(badTime)
	if _, _, _, err := selectValidAgentReceipt(data, agent, binding); err == nil || !strings.Contains(err.Error(), "generated_at") {
		t.Fatalf("nondeterministic generated_at was not rejected: %v", err)
	}
}

func TestLocalReceiptRejectsMissingCatalogModelBeforeInference(t *testing.T) {
	var inferenceCalls atomic.Int32
	mux := http.NewServeMux()
	mux.HandleFunc("/models", func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(`{"data":[{"id":"some-other-model","status":{"value":"loaded"}}]}`))
	})
	mux.HandleFunc("/v1/chat/completions", func(w http.ResponseWriter, r *http.Request) {
		inferenceCalls.Add(1)
		w.WriteHeader(http.StatusInternalServerError)
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()
	agent := testLocalAgent(srv.URL + "/v1/chat/completions")
	binding := testBinding(agent)
	prompt, artifact := writePrompt(t, "review evidence")
	_, report, err := callLocalOpenAICompatible(agent, prompt, artifact, 1<<20, binding)
	if err == nil || report == nil || report.PreAttestation.Attested || inferenceCalls.Load() != 0 {
		t.Fatalf("missing requested model must fail before inference: err=%v report=%+v calls=%d", err, report, inferenceCalls.Load())
	}
}

func TestLocalReceiptRejectsCatalogIdentityChangeAfterInference(t *testing.T) {
	var catalogCalls atomic.Int32
	var server *httptest.Server
	mux := http.NewServeMux()
	mux.HandleFunc("/models", func(w http.ResponseWriter, r *http.Request) {
		if catalogCalls.Add(1) == 1 {
			_, _ = w.Write([]byte(`{"data":[{"id":"Qwen3.8-27B-Q4_K_M","status":{"value":"loaded"}}]}`))
			return
		}
		_, _ = w.Write([]byte(`{"data":[{"id":"replacement-model","status":{"value":"loaded"}}]}`))
	})
	mux.HandleFunc("/v1/chat/completions", func(w http.ResponseWriter, r *http.Request) {
		agent := testLocalAgent(server.URL + "/v1/chat/completions")
		binding := testBinding(agent)
		data, _ := json.Marshal(validTestReceipt(agent, binding))
		_ = json.NewEncoder(w).Encode(map[string]any{"model": agent.ModelID, "choices": []any{map[string]any{"finish_reason": "stop", "message": map[string]any{"content": string(data)}}}})
	})
	server = httptest.NewServer(mux)
	defer server.Close()
	agent := testLocalAgent(server.URL + "/v1/chat/completions")
	binding := testBinding(agent)
	prompt, artifact := writePrompt(t, "review evidence")
	_, report, err := callLocalOpenAICompatible(agent, prompt, artifact, 1<<20, binding)
	if err == nil || report == nil || report.ModelAttested || !report.PreAttestation.Attested || report.PostAttestation.Attested {
		t.Fatalf("catalog identity change must reject receipt: err=%v report=%+v", err, report)
	}
}

func TestLocalReceiptRejectsResponseModelMismatch(t *testing.T) {
	var server *httptest.Server
	server = httptest.NewServer(modelCatalogOr(t, func(w http.ResponseWriter, r *http.Request) {
		agent := testLocalAgent(server.URL + "/v1/chat/completions")
		binding := testBinding(agent)
		data, _ := json.Marshal(validTestReceipt(agent, binding))
		_ = json.NewEncoder(w).Encode(map[string]any{
			"model": "different-model",
			"choices": []any{map[string]any{
				"finish_reason": "stop",
				"message":       map[string]any{"content": string(data)},
			}},
		})
	}))
	defer server.Close()

	agent := testLocalAgent(server.URL + "/v1/chat/completions")
	binding := testBinding(agent)
	prompt, artifact := writePrompt(t, "review evidence")
	_, report, err := callLocalOpenAICompatible(agent, prompt, artifact, 1<<20, binding)
	if err == nil {
		t.Fatal("response-model mismatch must fail closed")
	}
	if report == nil || len(report.Attempts) == 0 || report.Attempts[0].ResponseModelBinding != "MISMATCH_REJECTED" || report.Attempts[0].ParseStatus != "RESPONSE_MODEL_MISMATCH" {
		t.Fatalf("mismatch telemetry missing: %+v", report)
	}
}

func TestLocalReceiptRejectsDuplicateEnvelopeKeys(t *testing.T) {
	var server *httptest.Server
	server = httptest.NewServer(modelCatalogOr(t, func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"choices":[],"choices":[]}`)
	}))
	defer server.Close()

	agent := testLocalAgent(server.URL + "/v1/chat/completions")
	binding := testBinding(agent)
	prompt, artifact := writePrompt(t, "review evidence")
	_, report, err := callLocalOpenAICompatible(agent, prompt, artifact, 1<<20, binding)
	if err == nil {
		t.Fatal("duplicate envelope keys must be rejected")
	}
	if report == nil || len(report.Attempts) == 0 || report.Attempts[0].ParseStatus != "INVALID_OPENAI_ENVELOPE" {
		t.Fatalf("duplicate-key rejection telemetry missing: %+v", report)
	}
}
