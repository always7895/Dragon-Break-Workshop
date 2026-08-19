package nexusresolver

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
)

func TestResolveUsesAPIKeyAndKeepsURLsEphemeral(t *testing.T) {
	var calls int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		atomic.AddInt32(&calls, 1)
		if got, want := r.Header.Get("APIKEY"), "test-key"; got != want {
			t.Fatalf("APIKEY header = %q, want %q", got, want)
		}
		if r.Header.Get("Application-Name") == "" || r.Header.Get("Application-Version") == "" {
			t.Fatal("missing application identity headers")
		}
		switch r.URL.Path {
		case "/games/skyrimspecialedition/mods/1/files/101/download_link.json":
			_, _ = w.Write([]byte(`[{"name":"B","short_name":"b","URI":"https://cdn-b.example/file?sig=secret-b"},{"name":"A","short_name":"a","URI":"https://cdn-a.example/file?sig=secret-a"}]`))
		case "/games/skyrimspecialedition/mods/2/files/202/download_link.json":
			_, _ = w.Write([]byte(`[{"name":"A","short_name":"a","URI":"https://cdn-a.example/other?sig=secret-c"}]`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()

	client := NewClient()
	client.V1BaseURL = server.URL
	result, err := client.Resolve(context.Background(), manifestBytes(t, false), "test-key")
	if err != nil {
		t.Fatal(err)
	}
	if got := atomic.LoadInt32(&calls); got != 2 {
		t.Fatalf("provider calls = %d, want 2", got)
	}
	if !result.ProposalOnly || !result.ProviderCallsMade || !result.EphemeralLinksResolved || result.DownloadURLsPersisted || result.DownloadAuthorized {
		t.Fatalf("unexpected safety result: %+v", result)
	}
	if len(result.Entries) != 2 || result.Entries[0].CandidateID != "nexus:skyrimspecialedition:1" || result.Entries[1].CandidateID != "nexus:skyrimspecialedition:2" {
		t.Fatalf("entries are not deterministic: %+v", result.Entries)
	}
	if got := result.Entries[0].URLs; len(got) != 2 || got[0] != "https://cdn-a.example/file?sig=secret-a" || got[1] != "https://cdn-b.example/file?sig=secret-b" {
		t.Fatalf("unexpected in-memory URLs: %#v", got)
	}
	if result.Entries[0].LinkCount != 2 || len(result.Entries[0].LinkSetSHA256) != 64 {
		t.Fatalf("unexpected resolution proof: %+v", result.Entries[0])
	}

	encoded, err := json.Marshal(result)
	if err != nil {
		t.Fatal(err)
	}
	text := string(encoded)
	for _, forbidden := range []string{"cdn-a.example", "cdn-b.example", "secret-a", "secret-b", "secret-c", "test-key"} {
		if strings.Contains(text, forbidden) {
			t.Fatalf("serialized result leaked %q: %s", forbidden, text)
		}
	}
}

func TestResolveRequiresAPIKeyBeforeProviderCall(t *testing.T) {
	var calls int32
	server := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) {
		atomic.AddInt32(&calls, 1)
	}))
	defer server.Close()
	client := NewClient()
	client.V1BaseURL = server.URL
	_, err := client.Resolve(context.Background(), manifestBytes(t, false), " ")
	if !errors.Is(err, ErrMissingAPIKey) {
		t.Fatalf("error = %v, want ErrMissingAPIKey", err)
	}
	if got := atomic.LoadInt32(&calls); got != 0 {
		t.Fatalf("provider calls = %d, want 0", got)
	}
}

func TestResolveRejectsUnsafeDownloadURI(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte(`[{"URI":"http://cdn.example/file"}]`))
	}))
	defer server.Close()
	client := NewClient()
	client.V1BaseURL = server.URL
	_, err := client.Resolve(context.Background(), oneEntryManifestBytes(t), "test-key")
	if err == nil || !strings.Contains(err.Error(), "unsafe URI") {
		t.Fatalf("error = %v, want unsafe URI rejection", err)
	}
}

func TestResolveFailsClosedOnRateLimit(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusTooManyRequests)
	}))
	defer server.Close()
	client := NewClient()
	client.V1BaseURL = server.URL
	_, err := client.Resolve(context.Background(), oneEntryManifestBytes(t), "test-key")
	if !errors.Is(err, ErrRateLimited) {
		t.Fatalf("error = %v, want ErrRateLimited", err)
	}
}

func TestResolveRejectsOpenManifestSafetyBoundaryBeforeProviderCall(t *testing.T) {
	var calls int32
	server := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) {
		atomic.AddInt32(&calls, 1)
	}))
	defer server.Close()
	client := NewClient()
	client.V1BaseURL = server.URL
	_, err := client.Resolve(context.Background(), manifestBytes(t, true), "test-key")
	if err == nil || !strings.Contains(err.Error(), "safety boundary is open") {
		t.Fatalf("error = %v, want safety rejection", err)
	}
	if got := atomic.LoadInt32(&calls); got != 0 {
		t.Fatalf("provider calls = %d, want 0", got)
	}
}

func TestResolveRejectsNonHTTPSNonLoopbackAPIBase(t *testing.T) {
	client := NewClient()
	client.V1BaseURL = "http://example.com/v1"
	_, err := client.Resolve(context.Background(), oneEntryManifestBytes(t), "test-key")
	if err == nil || !strings.Contains(err.Error(), "must use HTTPS") {
		t.Fatalf("error = %v, want HTTPS rejection", err)
	}
}

func oneEntryManifestBytes(t *testing.T) []byte {
	t.Helper()
	result := acquisitionmanifest.Result{
		SchemaVersion:       acquisitionmanifest.ResultSchemaVersion,
		Provider:            acquisitionmanifest.ProviderNexus,
		GameDomain:          "skyrimspecialedition",
		ProposalSHA256:      strings.Repeat("A", 64),
		FileSelectionSHA256: strings.Repeat("B", 64),
		Entries: []acquisitionmanifest.Entry{{
			CandidateID:  "nexus:skyrimspecialedition:1",
			GameScopedID: 1,
			FileID:       101,
			FileName:     "one.zip",
			Version:      "1.0",
		}},
		ProposalOnly: true,
	}
	data, err := json.Marshal(result)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func manifestBytes(t *testing.T, openSafety bool) []byte {
	t.Helper()
	result := acquisitionmanifest.Result{
		SchemaVersion:       acquisitionmanifest.ResultSchemaVersion,
		Provider:            acquisitionmanifest.ProviderNexus,
		GameDomain:          "skyrimspecialedition",
		ProposalSHA256:      strings.Repeat("A", 64),
		FileSelectionSHA256: strings.Repeat("B", 64),
		Entries: []acquisitionmanifest.Entry{
			{CandidateID: "nexus:skyrimspecialedition:2", GameScopedID: 2, FileID: 202, FileName: "two.zip", Version: "2.0"},
			{CandidateID: "nexus:skyrimspecialedition:1", GameScopedID: 1, FileID: 101, FileName: "one.zip", Version: "1.0"},
		},
		ProposalOnly:       true,
		DownloadAuthorized: openSafety,
	}
	data, err := json.Marshal(result)
	if err != nil {
		t.Fatal(err)
	}
	return data
}
