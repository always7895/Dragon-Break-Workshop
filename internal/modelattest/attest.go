package modelattest

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/netx"
)

const SchemaVersion = "modops.local-model-attestation.v1"

type Model struct {
	ID           string `json:"id"`
	Path         string `json:"path,omitempty"`
	Status       string `json:"status,omitempty"`
	StatusFailed bool   `json:"status_failed"`
}

type Snapshot struct {
	SchemaVersion      string   `json:"schema_version"`
	RequestedModelID   string   `json:"requested_model_id"`
	ChatEndpoint       string   `json:"chat_endpoint"`
	CatalogEndpoint    string   `json:"catalog_endpoint,omitempty"`
	CatalogKind        string   `json:"catalog_kind,omitempty"`
	HTTPStatus         int      `json:"http_status,omitempty"`
	ResponseBytes      int      `json:"response_bytes"`
	ResponseSHA256     string   `json:"response_sha256,omitempty"`
	Models             []Model  `json:"models,omitempty"`
	MatchMode          string   `json:"match_mode,omitempty"`
	MatchedModelID     string   `json:"matched_model_id,omitempty"`
	MatchedModelStatus string   `json:"matched_model_status,omitempty"`
	ModelPresent       bool     `json:"model_present"`
	ModelFailed        bool     `json:"model_failed"`
	Attested           bool     `json:"attested"`
	Problems           []string `json:"problems,omitempty"`
}

// Attest queries the loopback llama.cpp model catalog without triggering a
// cloud request. Router mode is checked through /models first; single-model
// mode falls back to /v1/models. A requested model must already be represented
// in the catalog. This prevents a router default-model fallback from being
// counted as an independent model identity.
func Attest(ctx context.Context, chatEndpoint, requestedModel string, timeout time.Duration, maxBytes int64) Snapshot {
	report := Snapshot{SchemaVersion: SchemaVersion, RequestedModelID: requestedModel, ChatEndpoint: chatEndpoint}
	if strings.TrimSpace(requestedModel) == "" {
		report.Problems = append(report.Problems, "requested model id is empty")
		return report
	}
	candidates, err := catalogURLs(chatEndpoint)
	if err != nil {
		report.Problems = append(report.Problems, err.Error())
		return report
	}
	if maxBytes <= 0 {
		maxBytes = 4 * 1024 * 1024
	}
	client := netx.NewLoopbackClient(timeout)
	var lastProblem string
	for _, candidate := range candidates {
		snap, retryable := queryCatalog(ctx, client, candidate.URL, candidate.Kind, requestedModel, maxBytes)
		snap.SchemaVersion = SchemaVersion
		snap.RequestedModelID = requestedModel
		snap.ChatEndpoint = chatEndpoint
		if snap.Attested || !retryable {
			return snap
		}
		if len(snap.Problems) > 0 {
			lastProblem = strings.Join(snap.Problems, "; ")
		}
	}
	if lastProblem == "" {
		lastProblem = "no supported local model catalog endpoint was available"
	}
	report.Problems = append(report.Problems, lastProblem)
	return report
}

type catalogCandidate struct {
	URL  string
	Kind string
}

func catalogURLs(chatEndpoint string) ([]catalogCandidate, error) {
	if !netx.IsLoopbackURL(chatEndpoint) {
		return nil, errors.New("local model attestation requires a loopback HTTP(S) endpoint")
	}
	u, err := url.Parse(chatEndpoint)
	if err != nil {
		return nil, err
	}
	path := strings.TrimRight(u.Path, "/")
	basePath := path
	for _, suffix := range []string{"/v1/chat/completions", "/chat/completions", "/v1/models", "/models", "/v1"} {
		if strings.HasSuffix(basePath, suffix) {
			basePath = strings.TrimSuffix(basePath, suffix)
			break
		}
	}
	makeURL := func(path string) string {
		c := *u
		c.Path = strings.TrimRight(basePath, "/") + path
		c.RawQuery = ""
		c.Fragment = ""
		return c.String()
	}
	return []catalogCandidate{
		{URL: makeURL("/models"), Kind: "LLAMA_CPP_ROUTER_MODELS"},
		{URL: makeURL("/v1/models"), Kind: "OPENAI_COMPAT_MODELS"},
	}, nil
}

func queryCatalog(ctx context.Context, client *http.Client, rawURL, kind, requestedModel string, maxBytes int64) (Snapshot, bool) {
	out := Snapshot{CatalogEndpoint: rawURL, CatalogKind: kind}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
	if err != nil {
		out.Problems = append(out.Problems, err.Error())
		return out, true
	}
	resp, err := client.Do(req)
	if err != nil {
		out.Problems = append(out.Problems, err.Error())
		return out, true
	}
	defer resp.Body.Close()
	out.HTTPStatus = resp.StatusCode
	data, err := io.ReadAll(io.LimitReader(resp.Body, maxBytes+1))
	if err != nil {
		out.Problems = append(out.Problems, err.Error())
		return out, true
	}
	out.ResponseBytes = len(data)
	out.ResponseSHA256 = hashx.Bytes(data)
	if int64(len(data)) > maxBytes {
		out.Problems = append(out.Problems, "model catalog response exceeded configured bound")
		return out, false
	}
	if resp.StatusCode == http.StatusNotFound || resp.StatusCode == http.StatusMethodNotAllowed {
		out.Problems = append(out.Problems, fmt.Sprintf("catalog endpoint returned HTTP %d", resp.StatusCode))
		return out, true
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		out.Problems = append(out.Problems, fmt.Sprintf("catalog endpoint returned HTTP %d", resp.StatusCode))
		return out, false
	}
	models, err := parseCatalog(data)
	if err != nil {
		out.Problems = append(out.Problems, err.Error())
		return out, true
	}
	out.Models = models
	match, mode := findModel(models, requestedModel)
	if mode == "" {
		out.Problems = append(out.Problems, "requested model id was not present in the local catalog")
		return out, false
	}
	out.MatchMode = mode
	out.MatchedModelID = match.ID
	out.MatchedModelStatus = match.Status
	out.ModelPresent = true
	out.ModelFailed = match.StatusFailed
	if match.StatusFailed {
		out.Problems = append(out.Problems, "requested model catalog entry is marked failed")
		return out, false
	}
	out.Attested = true
	return out, false
}

func parseCatalog(data []byte) ([]Model, error) {
	var envelope struct {
		Data []json.RawMessage `json:"data"`
	}
	if err := jsonx.DecodeOneUnique(data, &envelope, false, true); err != nil {
		return nil, fmt.Errorf("decode model catalog: %w", err)
	}
	if envelope.Data == nil {
		return nil, errors.New("model catalog does not contain a data array")
	}
	seen := map[string]bool{}
	models := make([]Model, 0, len(envelope.Data))
	for _, raw := range envelope.Data {
		var item map[string]json.RawMessage
		if err := json.Unmarshal(raw, &item); err != nil {
			return nil, fmt.Errorf("decode model catalog entry: %w", err)
		}
		var id string
		if err := json.Unmarshal(item["id"], &id); err != nil || strings.TrimSpace(id) == "" {
			return nil, errors.New("model catalog entry has no valid id")
		}
		id = strings.TrimSpace(id)
		key := strings.ToLower(id)
		if seen[key] {
			return nil, fmt.Errorf("model catalog contains duplicate id: %s", id)
		}
		seen[key] = true
		model := Model{ID: id}
		_ = json.Unmarshal(item["path"], &model.Path)
		if rawStatus, ok := item["status"]; ok {
			var statusObj struct {
				Value  string `json:"value"`
				Failed bool   `json:"failed"`
			}
			if err := json.Unmarshal(rawStatus, &statusObj); err == nil {
				model.Status = strings.TrimSpace(statusObj.Value)
				model.StatusFailed = statusObj.Failed
			} else {
				var statusText string
				if json.Unmarshal(rawStatus, &statusText) == nil {
					model.Status = strings.TrimSpace(statusText)
				}
			}
		}
		models = append(models, model)
	}
	sort.Slice(models, func(i, j int) bool { return strings.ToLower(models[i].ID) < strings.ToLower(models[j].ID) })
	return models, nil
}

func findModel(models []Model, requested string) (Model, string) {
	requested = strings.TrimSpace(requested)
	for _, model := range models {
		if model.ID == requested {
			return model, "EXACT"
		}
	}
	var folded []Model
	for _, model := range models {
		if strings.EqualFold(model.ID, requested) {
			folded = append(folded, model)
		}
	}
	if len(folded) == 1 {
		return folded[0], "CASE_INSENSITIVE_UNIQUE"
	}
	target := canonicalModelID(requested)
	var canonical []Model
	for _, model := range models {
		if canonicalModelID(model.ID) == target {
			canonical = append(canonical, model)
		}
	}
	if target != "" && len(canonical) == 1 {
		return canonical[0], "CANONICAL_UNIQUE"
	}
	return Model{}, ""
}

func canonicalModelID(value string) string {
	value = strings.ToLower(strings.TrimSpace(value))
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
	return strings.Trim(b.String(), "-")
}
