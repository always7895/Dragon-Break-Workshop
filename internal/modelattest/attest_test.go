package modelattest

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestAttestRouterExact(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("/models", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"data":[{"id":"Qwen3.8-27B-Q4_K_M","status":{"value":"loaded"}},{"id":"ornith-1.0-35b-Q4_K_M","status":{"value":"unloaded"}}]}`))
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()
	got := Attest(context.Background(), srv.URL+"/v1/chat/completions", "Qwen3.8-27B-Q4_K_M", time.Second, 1<<20)
	if !got.Attested || got.MatchMode != "EXACT" || got.MatchedModelStatus != "loaded" {
		t.Fatalf("unexpected attestation: %+v", got)
	}
}

func TestAttestRejectsDefaultFallbackIdentity(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("/models", func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(`{"data":[{"id":"default-model","status":{"value":"loaded"}}]}`))
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()
	got := Attest(context.Background(), srv.URL+"/v1/chat/completions", "missing-model", time.Second, 1<<20)
	if got.Attested || !strings.Contains(strings.Join(got.Problems, " "), "not present") {
		t.Fatalf("missing model should not attest: %+v", got)
	}
}

func TestAttestFallsBackToV1Models(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("/models", func(w http.ResponseWriter, r *http.Request) { http.NotFound(w, r) })
	mux.HandleFunc("/v1/models", func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(`{"object":"list","data":[{"id":"gpt-oss-20b-MXFP4"}]}`))
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()
	got := Attest(context.Background(), srv.URL+"/v1/chat/completions", "gpt-oss-20b-MXFP4", time.Second, 1<<20)
	if !got.Attested || got.CatalogKind != "OPENAI_COMPAT_MODELS" {
		t.Fatalf("unexpected fallback attestation: %+v", got)
	}
}

func TestParseCatalogRejectsRecursiveLookalike(t *testing.T) {
	_, err := parseCatalog([]byte(`{"meta":{"name":"fake-model"}}`))
	if err == nil {
		t.Fatal("catalog without data array must fail")
	}
}
