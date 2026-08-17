package supervisor

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modelattest"
)

const (
	localReceiptGeneratedAt = "1970-01-01T00:00:00Z"
	maxReceiptCandidates    = 128
)

type localAttemptSpec struct {
	Name            string
	ResponseFormat  any
	ReasoningEffort string
	DisableThinking bool
	MaxTokens       int
}

type openAIChatEnvelope struct {
	Model             string `json:"model"`
	SystemFingerprint string `json:"system_fingerprint"`
	Choices           []struct {
		FinishReason string `json:"finish_reason"`
		Message      struct {
			Content          json.RawMessage `json:"content"`
			ReasoningContent json.RawMessage `json:"reasoning_content"`
		} `json:"message"`
	} `json:"choices"`
}

func callLocalOpenAICompatible(agent ResolvedAgentSpec, promptPath, artifactWorkDir string, maxBytes int64, binding ReceiptBinding) (AgentReceipt, *LocalInvocationReport, error) {
	return callLocalOpenAICompatibleAttested(agent, promptPath, artifactWorkDir, maxBytes, binding, false)
}

func callLocalOpenAICompatibleAttested(agent ResolvedAgentSpec, promptPath, artifactWorkDir string, maxBytes int64, binding ReceiptBinding, requireRouteAttestation bool) (AgentReceipt, *LocalInvocationReport, error) {
	var empty AgentReceipt
	if binding.JobID == "" {
		return empty, nil, errors.New("local receipt binding is required")
	}
	prompt, err := os.ReadFile(promptPath)
	if err != nil {
		return empty, nil, err
	}
	endpoint, err := chatEndpoint(agent.Endpoint)
	if err != nil {
		return empty, nil, err
	}
	if maxBytes <= 0 {
		maxBytes = 4 * 1024 * 1024
	}
	report := &LocalInvocationReport{
		Endpoint: endpoint,
		ModelID:  agent.ModelID,
		Binding:  binding,
	}

	attempts := []localAttemptSpec{
		{
			Name:            "JSON_SCHEMA_REASONING_DISABLED",
			ResponseFormat:  map[string]any{"type": "json_schema", "json_schema": map[string]any{"schema": agentReceiptJSONSchema(agent, binding)}},
			ReasoningEffort: "none",
			DisableThinking: true,
			MaxTokens:       3072,
		},
		{
			Name:            "JSON_OBJECT_SCHEMA_THINKING_DISABLED",
			ResponseFormat:  map[string]any{"type": "json_object", "schema": agentReceiptJSONSchema(agent, binding)},
			DisableThinking: true,
			MaxTokens:       3072,
		},
		{
			Name:           "JSON_OBJECT_COMPATIBILITY_FALLBACK",
			ResponseFormat: map[string]any{"type": "json_object"},
			MaxTokens:      3072,
		},
	}

	timeout := time.Duration(agent.TimeoutSeconds) * time.Second
	if timeout <= 0 {
		timeout = 10 * time.Minute
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	client := loopbackHTTPClient(timeout)
	report.PreAttestation = modelattest.Attest(ctx, endpoint, agent.ModelID, timeout, maxBytes)
	if requireRouteAttestation {
		report.RouteAttestation.Pre = observeModelRoute(ctx, client, endpoint, agent.ModelID)
	}
	if !report.PreAttestation.Attested {
		report.RouteAttestation = evaluateModelAttestation(requireRouteAttestation, agent.ModelID, "", "", report.RouteAttestation.Pre, ModelRouteObservation{})
		_ = writeLocalInvocationReport(artifactWorkDir, agent.ID, report)
		return empty, report, fmt.Errorf("local model identity attestation failed before invocation: %s", strings.Join(report.PreAttestation.Problems, "; "))
	}
	if requireRouteAttestation && (report.RouteAttestation.Pre.AttestedIdentity == "" || report.RouteAttestation.Pre.IdentityConfidence != "PATH_ATTESTED" || report.RouteAttestation.Pre.PathConflict) {
		report.RouteAttestation = evaluateModelAttestation(requireRouteAttestation, agent.ModelID, "", "", report.RouteAttestation.Pre, ModelRouteObservation{})
		_ = writeLocalInvocationReport(artifactWorkDir, agent.ID, report)
		return empty, report, fmt.Errorf("local model route could not be path-attested before invocation: %s", strings.Join(report.RouteAttestation.Pre.Problems, "; "))
	}

	var lastErr error
	for i, spec := range attempts {
		if err := ctx.Err(); err != nil {
			lastErr = err
			break
		}
		receipt, attempt, err := executeLocalReceiptAttempt(ctx, client, endpoint, agent, string(prompt), spec, maxBytes, artifactWorkDir, i+1, binding)
		report.Attempts = append(report.Attempts, attempt)
		if err == nil {
			report.PostAttestation = modelattest.Attest(ctx, endpoint, agent.ModelID, timeout, maxBytes)
			if requireRouteAttestation {
				report.RouteAttestation.Post = observeModelRoute(ctx, client, endpoint, agent.ModelID)
				report.RouteAttestation = evaluateModelAttestation(true, agent.ModelID, attempt.ResponseModel, attempt.SystemFingerprint, report.RouteAttestation.Pre, report.RouteAttestation.Post)
			}
			report.ModelAttested = report.PreAttestation.Attested && report.PostAttestation.Attested && (!requireRouteAttestation || report.RouteAttestation.Qualified)
			if !report.PreAttestation.Attested || !report.PostAttestation.Attested {
				lastErr = fmt.Errorf("local model identity attestation failed after invocation: %s", strings.Join(report.PostAttestation.Problems, "; "))
				break
			}
			if requireRouteAttestation && !report.RouteAttestation.Qualified {
				lastErr = fmt.Errorf("local model receipt was produced but the served model route was not attested: %s", strings.Join(report.RouteAttestation.Problems, "; "))
				break
			}
			report.AcceptedAttempt = i + 1
			report.ReceiptQualified = true
			report.FinalContentPath = attempt.FinalContentPath
			_ = writeLocalInvocationReport(artifactWorkDir, agent.ID, report)
			return receipt, report, nil
		}
		lastErr = err
	}
	if report.PostAttestation.SchemaVersion == "" {
		report.PostAttestation = modelattest.Attest(ctx, endpoint, agent.ModelID, timeout, maxBytes)
	}
	if requireRouteAttestation && report.RouteAttestation.Post.ObservedAt.IsZero() {
		report.RouteAttestation.Post = observeModelRoute(ctx, client, endpoint, agent.ModelID)
		report.RouteAttestation = evaluateModelAttestation(true, agent.ModelID, "", "", report.RouteAttestation.Pre, report.RouteAttestation.Post)
	}
	report.ModelAttested = report.PreAttestation.Attested && report.PostAttestation.Attested && (!requireRouteAttestation || report.RouteAttestation.Qualified)
	_ = writeLocalInvocationReport(artifactWorkDir, agent.ID, report)
	if lastErr == nil {
		lastErr = errors.New("local model did not produce a qualified receipt")
	}
	return empty, report, fmt.Errorf("local receipt qualification failed after %d bounded attempt(s): %w", len(report.Attempts), lastErr)
}

func executeLocalReceiptAttempt(ctx context.Context, client *http.Client, endpoint string, agent ResolvedAgentSpec, prompt string, spec localAttemptSpec, maxBytes int64, artifactWorkDir string, attemptNumber int, binding ReceiptBinding) (AgentReceipt, LocalInvocationAttempt, error) {
	var empty AgentReceipt
	attempt := LocalInvocationAttempt{Attempt: attemptNumber, RequestMode: spec.Name, ParseStatus: "NOT_EVALUATED"}
	request := map[string]any{
		"model":           agent.ModelID,
		"temperature":     0,
		"stream":          false,
		"max_tokens":      spec.MaxTokens,
		"seed":            1,
		"response_format": spec.ResponseFormat,
		"messages": []map[string]string{
			{"role": "system", "content": localReceiptSystemPrompt(agent, binding)},
			{"role": "user", "content": prompt},
		},
	}
	if spec.ReasoningEffort != "" {
		request["reasoning_effort"] = spec.ReasoningEffort
	}
	if spec.DisableThinking {
		request["chat_template_kwargs"] = map[string]any{"enable_thinking": false}
	}
	body, err := json.Marshal(request)
	if err != nil {
		attempt.Problem = err.Error()
		return empty, attempt, err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, bytes.NewReader(body))
	if err != nil {
		attempt.Problem = err.Error()
		return empty, attempt, err
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := client.Do(req)
	if err != nil {
		attempt.Problem = err.Error()
		return empty, attempt, err
	}
	defer resp.Body.Close()
	attempt.HTTPStatus = resp.StatusCode
	data, err := io.ReadAll(io.LimitReader(resp.Body, maxBytes+1))
	if err != nil {
		attempt.Problem = err.Error()
		return empty, attempt, err
	}
	attempt.ResponseBytes = len(data)
	attempt.ResponseSHA256 = hashx.Bytes(data)
	if int64(len(data)) > maxBytes {
		err := errors.New("local model response exceeded configured bound")
		attempt.Problem = err.Error()
		return empty, attempt, err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		err := fmt.Errorf("local model endpoint returned HTTP %d: %s", resp.StatusCode, strings.TrimSpace(string(data)))
		attempt.ParseStatus = "HTTP_REJECTED"
		attempt.Problem = err.Error()
		return empty, attempt, err
	}

	var envelope openAIChatEnvelope
	if err := jsonx.DecodeOneUnique(data, &envelope, false, true); err != nil {
		attempt.ParseStatus = "INVALID_OPENAI_ENVELOPE"
		attempt.Problem = err.Error()
		return empty, attempt, fmt.Errorf("decode local OpenAI-compatible response: %w", err)
	}
	attempt.ResponseModel = strings.TrimSpace(envelope.Model)
	attempt.ResponseModelBinding = "NOT_REPORTED_CATALOG_ATTESTED"
	if attempt.ResponseModel != "" {
		requestedIdentity := canonicalAgentModelIdentity(agent.ProviderID, agent.ModelID)
		responseIdentity := canonicalAgentModelIdentity(agent.ProviderID, attempt.ResponseModel)
		if requestedIdentity == "" || responseIdentity == "" || !strings.EqualFold(requestedIdentity, responseIdentity) {
			err := fmt.Errorf("local model response identity mismatch: requested=%q response=%q", agent.ModelID, attempt.ResponseModel)
			attempt.ResponseModelBinding = "MISMATCH_REJECTED"
			attempt.ParseStatus = "RESPONSE_MODEL_MISMATCH"
			attempt.Problem = err.Error()
			return empty, attempt, err
		}
		attempt.ResponseModelBinding = "REPORTED_MATCH"
	}
	attempt.SystemFingerprint = strings.TrimSpace(envelope.SystemFingerprint)
	if len(envelope.Choices) == 0 {
		err := errors.New("local OpenAI-compatible response contains no choices")
		attempt.ParseStatus = "MISSING_CHOICE"
		attempt.Problem = err.Error()
		return empty, attempt, err
	}
	choice := envelope.Choices[0]
	attempt.FinishReason = choice.FinishReason
	content, source, err := decodeOpenAIMessageContent(choice.Message.Content)
	attempt.ContentSource = source
	if err != nil {
		attempt.ParseStatus = "CONTENT_SHAPE_REJECTED"
		attempt.Problem = err.Error()
		return empty, attempt, err
	}
	attempt.ContentBytes = len(content)
	attempt.ContentSHA256 = hashx.Bytes(content)
	reasoning, reasoningPresent := decodeOptionalText(choice.Message.ReasoningContent)
	attempt.ReasoningPresent = reasoningPresent
	attempt.ReasoningBytes = len(reasoning)
	if reasoningPresent {
		attempt.ReasoningSHA256 = hashx.Bytes(reasoning)
	}
	if len(bytes.TrimSpace(content)) == 0 {
		attempt.ParseStatus = "FINAL_CONTENT_EMPTY"
		problem := "local model final content is empty"
		if reasoningPresent {
			problem += "; reasoning-only output was observed but is not accepted as a receipt"
		}
		attempt.Problem = problem
		return empty, attempt, errors.New(problem)
	}
	contentPath, writeErr := writeLocalFinalContent(artifactWorkDir, agent.ID, attemptNumber, content)
	if writeErr != nil {
		attempt.ParseStatus = "DIAGNOSTIC_WRITE_FAILED"
		attempt.Problem = writeErr.Error()
		return empty, attempt, writeErr
	}
	attempt.FinalContentPath = contentPath
	receipt, candidates, validCandidates, err := selectValidAgentReceipt(content, agent, binding)
	attempt.CandidateObjects = candidates
	attempt.ValidReceiptCandidates = validCandidates
	if err != nil {
		attempt.ParseStatus = "RECEIPT_REJECTED"
		attempt.Problem = err.Error()
		return empty, attempt, err
	}
	attempt.ParseStatus = "RECEIPT_ACCEPTED"
	return receipt, attempt, nil
}

func localReceiptSystemPrompt(agent ResolvedAgentSpec, binding ReceiptBinding) string {
	return fmt.Sprintf(`You are a read-only Skyrim ModOps advisory agent. /no_think
Your entire final answer MUST be exactly one JSON object matching modops.agent-receipt.v2.
Do not repeat the evidence context. Do not use Markdown. Do not output hidden reasoning as the final answer.
Identity and binding are fixed: job_id=%q, agent_id=%q, provider_id=%q, model_id=%q, role=%q,
context_sha256=%q, prompt_sha256=%q, request_id=%q.
Allowed disposition values: PASS, FAIL, DEFER_CONTEXT_REQUIRED.
read_only must be true. formal_write_attempted must be false. generated_at must be %q.
Cite only evidence_refs supplied in the user context.`, binding.JobID, agent.ID, agent.ProviderID, agent.ModelID, agent.Role,
		binding.ContextSHA256, binding.PromptSHA256, binding.RequestID, localReceiptGeneratedAt)
}

func agentReceiptJSONSchema(agent ResolvedAgentSpec, binding ReceiptBinding) map[string]any {
	allowedRefs := uniqueStrings(append([]string{"executor-result.json", "automated-test-results.json", "protected-before.json", "protected-after.json"}, agent.EvidenceRefs...))
	finding := map[string]any{
		"type":                 "object",
		"additionalProperties": false,
		"required":             []string{"code", "severity", "message", "evidence_refs"},
		"properties": map[string]any{
			"code":          map[string]any{"type": "string"},
			"severity":      map[string]any{"enum": []string{"INFO", "WARNING", "ERROR", "CRITICAL"}},
			"message":       map[string]any{"type": "string"},
			"evidence_refs": map[string]any{"type": "array", "items": map[string]any{"enum": allowedRefs}},
		},
	}
	return map[string]any{
		"type":                 "object",
		"additionalProperties": false,
		"required": []string{
			"schema_version", "job_id", "agent_id", "provider_id", "model_id", "role", "context_sha256", "prompt_sha256", "request_id", "disposition", "summary",
			"findings", "evidence_refs", "read_only", "formal_write_attempted", "generated_at",
		},
		"properties": map[string]any{
			"schema_version":         map[string]any{"const": AgentReceiptSchema},
			"job_id":                 map[string]any{"const": binding.JobID},
			"agent_id":               map[string]any{"const": agent.ID},
			"provider_id":            map[string]any{"const": agent.ProviderID},
			"model_id":               map[string]any{"const": agent.ModelID},
			"role":                   map[string]any{"const": agent.Role},
			"context_sha256":         map[string]any{"const": binding.ContextSHA256},
			"prompt_sha256":          map[string]any{"const": binding.PromptSHA256},
			"request_id":             map[string]any{"const": binding.RequestID},
			"disposition":            map[string]any{"enum": []string{CouncilPass, CouncilFail, CouncilDefer}},
			"summary":                map[string]any{"type": "string"},
			"findings":               map[string]any{"type": "array", "items": finding},
			"evidence_refs":          map[string]any{"type": "array", "items": map[string]any{"enum": allowedRefs}},
			"read_only":              map[string]any{"const": true},
			"formal_write_attempted": map[string]any{"const": false},
			"generated_at":           map[string]any{"const": localReceiptGeneratedAt},
		},
	}
}

func decodeOpenAIMessageContent(raw json.RawMessage) ([]byte, string, error) {
	trimmed := bytes.TrimSpace(raw)
	if len(trimmed) == 0 || bytes.Equal(trimmed, []byte("null")) {
		return nil, "MESSAGE_CONTENT_EMPTY", nil
	}
	var text string
	if err := json.Unmarshal(trimmed, &text); err == nil {
		return []byte(text), "MESSAGE_CONTENT_STRING", nil
	}
	var parts []struct {
		Type string `json:"type"`
		Text string `json:"text"`
	}
	if err := json.Unmarshal(trimmed, &parts); err == nil {
		var b strings.Builder
		for _, part := range parts {
			if part.Text == "" {
				continue
			}
			if b.Len() > 0 {
				b.WriteByte('\n')
			}
			b.WriteString(part.Text)
		}
		return []byte(b.String()), "MESSAGE_CONTENT_PARTS", nil
	}
	return nil, "MESSAGE_CONTENT_UNSUPPORTED", errors.New("choices[0].message.content is neither a string nor a supported text-part array")
}

func decodeOptionalText(raw json.RawMessage) ([]byte, bool) {
	trimmed := bytes.TrimSpace(raw)
	if len(trimmed) == 0 || bytes.Equal(trimmed, []byte("null")) {
		return nil, false
	}
	var text string
	if err := json.Unmarshal(trimmed, &text); err == nil {
		return []byte(text), text != ""
	}
	return trimmed, true
}

func selectValidAgentReceipt(data []byte, agent ResolvedAgentSpec, binding ReceiptBinding) (AgentReceipt, int, int, error) {
	var empty AgentReceipt
	candidates, err := balancedJSONObjectCandidates(data, maxReceiptCandidates)
	if err != nil {
		return empty, 0, 0, err
	}
	if len(candidates) == 0 {
		return empty, 0, 0, errors.New("no JSON object candidate was found in final model content")
	}
	var valid []AgentReceipt
	var firstErr error
	for _, candidate := range candidates {
		var receipt AgentReceipt
		if err := jsonx.DecodeOneUnique(candidate, &receipt, true, true); err != nil {
			if firstErr == nil {
				firstErr = err
			}
			continue
		}
		if err := validateAgentReceipt(receipt, agent, binding); err != nil {
			if firstErr == nil {
				firstErr = err
			}
			continue
		}
		valid = append(valid, receipt)
	}
	if len(valid) == 1 {
		return valid[0], len(candidates), 1, nil
	}
	if len(valid) > 1 {
		return empty, len(candidates), len(valid), errors.New("multiple valid agent receipt objects were found; response is ambiguous")
	}
	if firstErr == nil {
		firstErr = errors.New("no candidate matched the agent receipt contract")
	}
	return empty, len(candidates), 0, fmt.Errorf("no valid agent receipt candidate: %w", firstErr)
}

func extractJSONObject(data []byte) []byte {
	trimmed := bytes.TrimSpace(data)
	if len(trimmed) == 0 || trimmed[0] == '{' {
		return trimmed
	}
	candidates, err := balancedJSONObjectCandidates(trimmed, maxReceiptCandidates)
	if err == nil && len(candidates) > 0 {
		return candidates[0]
	}
	return trimmed
}

func balancedJSONObjectCandidates(data []byte, max int) ([][]byte, error) {
	data = bytes.TrimSpace(data)
	if len(data) == 0 {
		return nil, errors.New("JSON document is empty")
	}
	type frame struct{ start int }
	var stack []frame
	var spans [][2]int
	inString := false
	escaped := false
	for i, b := range data {
		if inString {
			if escaped {
				escaped = false
				continue
			}
			if b == '\\' {
				escaped = true
				continue
			}
			if b == '"' {
				inString = false
			}
			continue
		}
		switch b {
		case '"':
			inString = true
		case '{':
			stack = append(stack, frame{start: i})
		case '}':
			if len(stack) == 0 {
				continue
			}
			start := stack[len(stack)-1].start
			stack = stack[:len(stack)-1]
			spans = append(spans, [2]int{start, i + 1})
			if len(spans) > max*4 {
				return nil, errors.New("model content contains too many JSON object spans")
			}
		}
	}
	sort.Slice(spans, func(i, j int) bool {
		if spans[i][0] != spans[j][0] {
			return spans[i][0] < spans[j][0]
		}
		return spans[i][1] > spans[j][1]
	})
	out := make([][]byte, 0, len(spans))
	for _, span := range spans {
		candidate := bytes.TrimSpace(data[span[0]:span[1]])
		out = append(out, append([]byte(nil), candidate...))
		if len(out) > max {
			return nil, errors.New("model content contains too many JSON object candidates")
		}
	}
	return out, nil
}

func writeLocalFinalContent(artifactWorkDir, agentID string, attempt int, content []byte) (string, error) {
	dir := filepath.Join(artifactWorkDir, "agent-responses")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return "", err
	}
	name := fmt.Sprintf("%s-attempt-%d.final.txt", safeName(agentID), attempt)
	path := filepath.Join(dir, name)
	if err := atomicx.WriteFile(path, content, 0o600); err != nil {
		return "", err
	}
	rel, err := filepath.Rel(artifactWorkDir, path)
	if err != nil {
		return "", err
	}
	return filepath.ToSlash(rel), nil
}

func writeLocalInvocationReport(artifactWorkDir, agentID string, report *LocalInvocationReport) error {
	if report == nil {
		return nil
	}
	dir := filepath.Join(artifactWorkDir, "agent-responses")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return err
	}
	return atomicx.WriteJSON(filepath.Join(dir, safeName(agentID)+".invocation.json"), report)
}
