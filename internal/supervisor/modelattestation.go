package supervisor

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"path/filepath"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const maxModelAttestationResponseBytes = 2 * 1024 * 1024

type routerModelEntry struct {
	ID      string          `json:"id"`
	Model   string          `json:"model"`
	Status  json.RawMessage `json:"status"`
	Path    string          `json:"path"`
	InCache bool            `json:"in_cache"`
}

type routerModelsEnvelope struct {
	Data []routerModelEntry `json:"data"`
}

type routerPropsEnvelope struct {
	ModelPath string `json:"model_path"`
	BuildInfo string `json:"build_info"`
}

func modelAttestationURLs(chatURL, modelID string) (string, string, error) {
	u, err := url.Parse(chatURL)
	if err != nil {
		return "", "", err
	}
	path := strings.TrimRight(u.Path, "/")
	if !strings.HasSuffix(path, "/v1/chat/completions") {
		return "", "", errors.New("model attestation requires a /v1/chat/completions endpoint")
	}
	basePath := strings.TrimSuffix(path, "/v1/chat/completions")
	models := *u
	models.Path = basePath + "/v1/models"
	models.RawQuery = ""
	models.Fragment = ""
	props := *u
	props.Path = basePath + "/props"
	q := url.Values{}
	q.Set("model", modelID)
	props.RawQuery = q.Encode()
	props.Fragment = ""
	return models.String(), props.String(), nil
}

func observeModelRoute(ctx context.Context, client *http.Client, chatURL, modelID string) ModelRouteObservation {
	obs := ModelRouteObservation{ObservedAt: time.Now().UTC(), RequestedModelID: modelID}
	modelsURL, propsURL, err := modelAttestationURLs(chatURL, modelID)
	if err != nil {
		obs.Problems = append(obs.Problems, err.Error())
		return obs
	}
	obs.ModelsURL, obs.PropsURL = modelsURL, propsURL
	modelsData, status, err := getBounded(ctx, client, modelsURL, maxModelAttestationResponseBytes)
	obs.HTTPModelsStatus = status
	obs.ModelsResponseSHA256 = hashx.Bytes(modelsData)
	if err != nil {
		obs.Problems = append(obs.Problems, "model route inventory: "+err.Error())
		return obs
	}
	var envelope routerModelsEnvelope
	if err := jsonx.DecodeOneUnique(modelsData, &envelope, false, true); err != nil {
		obs.Problems = append(obs.Problems, "model route inventory JSON: "+err.Error())
		return obs
	}
	matches := matchingRouterEntries(envelope.Data, modelID)
	if len(matches) != 1 {
		obs.Problems = append(obs.Problems, fmt.Sprintf("model route inventory expected exactly one match for %q, got %d", modelID, len(matches)))
		return obs
	}
	route := matches[0]
	obs.RouteFound = true
	obs.RouteID = route.ID
	obs.RouteModel = route.Model
	obs.RouteStatus, obs.RouteFailed = parseRouterStatus(route.Status)
	obs.RoutePath = route.Path
	obs.RouteInCache = route.InCache
	if obs.RouteFailed {
		obs.Problems = append(obs.Problems, "router model entry is marked failed")
	}

	propsData, propsStatus, propsErr := getBounded(ctx, client, propsURL, maxModelAttestationResponseBytes)
	obs.HTTPPropsStatus = propsStatus
	obs.PropsResponseSHA256 = hashx.Bytes(propsData)
	if propsErr == nil {
		var props routerPropsEnvelope
		if err := jsonx.DecodeOneUnique(propsData, &props, false, true); err != nil {
			obs.Problems = append(obs.Problems, "model props JSON: "+err.Error())
		} else {
			obs.PropsModelPath = props.ModelPath
			obs.PropsBuildInfo = props.BuildInfo
		}
	} else {
		// /props is useful corroboration, but router /v1/models path attestation is
		// sufficient when it exposes an unambiguous model path.
		obs.Problems = append(obs.Problems, "model props unavailable: "+propsErr.Error())
	}

	routePathIdentity := ""
	propsPathIdentity := ""
	if strings.TrimSpace(obs.RoutePath) != "" {
		routePathIdentity = canonicalObservedModelPath(obs.RoutePath)
	}
	if strings.TrimSpace(obs.PropsModelPath) != "" {
		propsPathIdentity = canonicalObservedModelPath(obs.PropsModelPath)
	}
	if routePathIdentity != "" && propsPathIdentity != "" {
		obs.PathCorroborated = strings.EqualFold(routePathIdentity, propsPathIdentity)
		obs.PathConflict = !obs.PathCorroborated
		if obs.PathConflict {
			obs.Problems = append(obs.Problems, "router model path and model props path disagree")
		}
	}

	switch {
	case obs.PathConflict:
		obs.AttestedIdentity = ""
		obs.IdentitySource = "PATH_CONFLICT"
		obs.IdentityConfidence = "CONFLICT"
	case propsPathIdentity != "":
		obs.AttestedIdentity = propsPathIdentity
		obs.IdentitySource = "PROPS_MODEL_PATH"
		obs.IdentityConfidence = "PATH_ATTESTED"
	case routePathIdentity != "":
		obs.AttestedIdentity = routePathIdentity
		obs.IdentitySource = "ROUTER_MODEL_PATH"
		obs.IdentityConfidence = "PATH_ATTESTED"
	default:
		obs.AttestedIdentity = canonicalModelToken(firstNonEmpty(obs.RouteID, obs.RouteModel))
		obs.IdentitySource = "ROUTER_ID_ONLY"
		obs.IdentityConfidence = "LOW"
		obs.Problems = append(obs.Problems, "router did not expose a model path; route ID alone cannot prove model diversity")
	}
	return obs
}

func evaluateModelAttestation(required bool, requestedModelID, responseModel, fingerprint string, pre, post ModelRouteObservation) ModelRouteAttestation {
	att := ModelRouteAttestation{
		Required: required, RequestedModelID: requestedModelID, ResponseModel: responseModel,
		SystemFingerprint: fingerprint, Pre: pre, Post: post,
	}
	att.RouteStable = pre.RouteFound && post.RouteFound && pre.AttestedIdentity != "" && strings.EqualFold(pre.AttestedIdentity, post.AttestedIdentity)
	att.ResponseModelConsistent = responseModelMatches(responseModel, requestedModelID, pre)
	if !pre.RouteFound {
		att.Problems = append(att.Problems, "pre-invocation model route was not attested")
	}
	if !post.RouteFound {
		att.Problems = append(att.Problems, "post-invocation model route was not attested")
	}
	if !att.RouteStable {
		att.Problems = append(att.Problems, "model route identity was not stable across invocation")
	}
	if pre.IdentityConfidence != "PATH_ATTESTED" || post.IdentityConfidence != "PATH_ATTESTED" {
		att.Problems = append(att.Problems, "model route lacks path-backed attestation")
	}
	if responseModel != "" && !att.ResponseModelConsistent {
		att.Problems = append(att.Problems, "response model metadata did not match the requested router route")
	}
	att.EffectiveIdentity = pre.AttestedIdentity
	att.IdentitySource = pre.IdentitySource
	if pre.PathConflict || post.PathConflict {
		att.Problems = append(att.Problems, "model path corroboration reported a conflict")
	}
	if pre.RouteFailed || post.RouteFailed {
		att.Problems = append(att.Problems, "model route was marked failed")
	}
	att.Qualified = att.RouteStable && !pre.RouteFailed && !post.RouteFailed && !pre.PathConflict && !post.PathConflict && pre.IdentityConfidence == "PATH_ATTESTED" && post.IdentityConfidence == "PATH_ATTESTED"
	if !required && !att.Qualified {
		// Optional telemetry remains useful, but does not prevent a non-required
		// caller from retaining the diagnostic report.
		return att
	}
	return att
}

func getBounded(ctx context.Context, client *http.Client, rawURL string, maxBytes int64) ([]byte, int, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
	if err != nil {
		return nil, 0, err
	}
	resp, err := client.Do(req)
	if err != nil {
		return nil, 0, err
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, maxBytes+1))
	if err != nil {
		return nil, resp.StatusCode, err
	}
	if int64(len(data)) > maxBytes {
		return data, resp.StatusCode, errors.New("response exceeded attestation byte bound")
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return data, resp.StatusCode, fmt.Errorf("HTTP %d: %s", resp.StatusCode, strings.TrimSpace(string(data)))
	}
	return data, resp.StatusCode, nil
}

func parseRouterStatus(raw json.RawMessage) (string, bool) {
	trimmed := bytes.TrimSpace(raw)
	if len(trimmed) == 0 || bytes.Equal(trimmed, []byte("null")) {
		return "", false
	}
	var text string
	if json.Unmarshal(trimmed, &text) == nil {
		return strings.TrimSpace(text), false
	}
	var object struct {
		Value  string `json:"value"`
		Failed bool   `json:"failed"`
	}
	if json.Unmarshal(trimmed, &object) == nil {
		return strings.TrimSpace(object.Value), object.Failed
	}
	return "", true
}

func matchingRouterEntries(entries []routerModelEntry, modelID string) []routerModelEntry {
	var exact []routerModelEntry
	for _, entry := range entries {
		if strings.EqualFold(strings.TrimSpace(entry.ID), strings.TrimSpace(modelID)) || strings.EqualFold(strings.TrimSpace(entry.Model), strings.TrimSpace(modelID)) {
			exact = append(exact, entry)
		}
	}
	if len(exact) > 0 {
		return exact
	}
	token := canonicalModelToken(modelID)
	for _, entry := range entries {
		if canonicalModelToken(entry.ID) == token || canonicalModelToken(entry.Model) == token {
			exact = append(exact, entry)
		}
	}
	return exact
}

func responseModelMatches(responseModel, requested string, route ModelRouteObservation) bool {
	responseModel = strings.TrimSpace(responseModel)
	if responseModel == "" {
		return true // llama.cpp may intentionally not echo the requested model.
	}
	for _, candidate := range []string{requested, route.RouteID, route.RouteModel} {
		if strings.EqualFold(responseModel, strings.TrimSpace(candidate)) || canonicalModelToken(responseModel) == canonicalModelToken(candidate) {
			return true
		}
	}
	return false
}

func canonicalObservedModelPath(value string) string {
	value = strings.TrimSpace(strings.ReplaceAll(value, "\\", "/"))
	value = filepath.ToSlash(filepath.Clean(value))
	return "model-path:" + strings.ToLower(value)
}

func canonicalModelToken(value string) string {
	var b strings.Builder
	for _, r := range strings.ToLower(strings.TrimSpace(value)) {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') {
			b.WriteRune(r)
		}
	}
	return b.String()
}

func firstNonEmpty(values ...string) string {
	for _, value := range values {
		if strings.TrimSpace(value) != "" {
			return value
		}
	}
	return ""
}
