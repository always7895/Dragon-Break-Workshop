package supervisor

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func TestModelRouteAttestationUsesRouterPath(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/v1/models":
			_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]any{"id": "Qwen3.8-27B-Q4_K_M", "status": "loaded", "path": `E:\\Models\\Qwen.gguf`, "in_cache": true}}})
		case "/props":
			_ = json.NewEncoder(w).Encode(map[string]any{"model_path": `E:\\Models\\Qwen.gguf`, "build_info": "b123"})
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	client := loopbackHTTPClient(2 * time.Second)
	obs := observeModelRoute(context.Background(), client, server.URL+"/v1/chat/completions", "Qwen3.8-27B-Q4_K_M")
	if !obs.RouteFound || obs.IdentityConfidence != "PATH_ATTESTED" || obs.AttestedIdentity != "model-path:e:/models/qwen.gguf" {
		t.Fatalf("unexpected route observation: %+v", obs)
	}
	att := evaluateModelAttestation(true, "Qwen3.8-27B-Q4_K_M", "", "b123", obs, obs)
	if !att.Qualified || !att.RouteStable {
		t.Fatalf("path-backed attestation did not qualify: %+v", att)
	}
}

func TestModelRouteAttestationRejectsRouteIDOnly(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/v1/models":
			_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]any{"id": "alias-only", "status": "loaded"}}})
		case "/props":
			http.Error(w, "not available", http.StatusNotFound)
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	client := loopbackHTTPClient(2 * time.Second)
	obs := observeModelRoute(context.Background(), client, server.URL+"/v1/chat/completions", "alias-only")
	att := evaluateModelAttestation(true, "alias-only", "alias-only", "", obs, obs)
	if att.Qualified || obs.IdentityConfidence != "LOW" {
		t.Fatalf("route ID alone was accepted as diversity proof: obs=%+v att=%+v", obs, att)
	}
}

func TestModelRouteAttestationRejectsConflictingRouterAndPropsPaths(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/v1/models":
			_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]any{"id": "qwen", "status": "loaded", "path": `E:\\Models\\Qwen-A.gguf`, "in_cache": true}}})
		case "/props":
			_ = json.NewEncoder(w).Encode(map[string]any{"model_path": `E:\\Models\\Qwen-B.gguf`, "build_info": "b123"})
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	client := loopbackHTTPClient(2 * time.Second)
	obs := observeModelRoute(context.Background(), client, server.URL+"/v1/chat/completions", "qwen")
	att := evaluateModelAttestation(true, "qwen", "qwen", "b123", obs, obs)
	if !obs.PathConflict || obs.PathCorroborated || att.Qualified {
		t.Fatalf("conflicting model paths were accepted: obs=%+v att=%+v", obs, att)
	}
}

func TestModelRouteAttestationRejectsDuplicateJSONKeys(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/v1/models":
			_, _ = w.Write([]byte(`{"data":[{"id":"qwen","id":"evil","status":"loaded","path":"E:\\\\Models\\\\Qwen.gguf"}]}`))
		case "/props":
			_, _ = w.Write([]byte(`{"model_path":"E:\\\\Models\\\\Qwen.gguf"}`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	client := loopbackHTTPClient(2 * time.Second)
	obs := observeModelRoute(context.Background(), client, server.URL+"/v1/chat/completions", "qwen")
	if obs.RouteFound || len(obs.Problems) == 0 {
		t.Fatalf("duplicate-key router response was accepted: %+v", obs)
	}
}

func TestModelRouteAttestationAcceptsObjectStatus(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/v1/models":
			_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]any{"id": "qwen", "status": map[string]any{"value": "loaded", "failed": false}, "path": `E:\\Models\\Qwen.gguf`}}})
		case "/props":
			_ = json.NewEncoder(w).Encode(map[string]any{"model_path": `E:\\Models\\Qwen.gguf`})
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	obs := observeModelRoute(context.Background(), loopbackHTTPClient(2*time.Second), server.URL+"/v1/chat/completions", "qwen")
	if obs.RouteFailed || obs.RouteStatus != "loaded" || obs.IdentityConfidence != "PATH_ATTESTED" {
		t.Fatalf("object status was not accepted: %+v", obs)
	}
}

func TestModelRouteAttestationRejectsFailedObjectStatus(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/v1/models":
			_ = json.NewEncoder(w).Encode(map[string]any{"data": []any{map[string]any{"id": "qwen", "status": map[string]any{"value": "failed", "failed": true}, "path": `E:\\Models\\Qwen.gguf`}}})
		case "/props":
			_ = json.NewEncoder(w).Encode(map[string]any{"model_path": `E:\\Models\\Qwen.gguf`})
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	obs := observeModelRoute(context.Background(), loopbackHTTPClient(2*time.Second), server.URL+"/v1/chat/completions", "qwen")
	att := evaluateModelAttestation(true, "qwen", "qwen", "", obs, obs)
	if !obs.RouteFailed || att.Qualified {
		t.Fatalf("failed route status was accepted: obs=%+v att=%+v", obs, att)
	}
}
