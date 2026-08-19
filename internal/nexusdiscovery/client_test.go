package nexusdiscovery

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestDiscoverTrendingV3ProposalOnly(t *testing.T) {
	t.Parallel()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/games/skyrimspecialedition/trending-mods" {
			t.Fatalf("unexpected path: %s", r.URL.Path)
		}
		if got := r.Header.Get("APIKEY"); got != "" {
			t.Fatalf("trending request unexpectedly carried APIKEY")
		}
		if r.Header.Get("Application-Name") == "" || r.Header.Get("Application-Version") == "" {
			t.Fatalf("missing application identity headers")
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"data":{"mods":[{"game_scoped_id":12604,"name":"Example","version":"2.0"}]}}`))
	}))
	defer server.Close()

	client := NewClient()
	client.V3BaseURL = server.URL
	result, err := client.DiscoverTrending(context.Background(), DefaultGameDomain)
	if err != nil {
		t.Fatal(err)
	}
	if result.SchemaVersion != SchemaVersion || result.Provider != ProviderNexusMods || result.SourceAPI != "v3" {
		t.Fatalf("unexpected discovery identity: %+v", result)
	}
	if result.Mode != ModeTrending || len(result.Mods) != 1 || result.Mods[0].GameScopedID != 12604 {
		t.Fatalf("unexpected trending result: %+v", result)
	}
	assertClosedProductionBoundary(t, result)
}

func TestDiscoverTrendingAcceptsDirectArrayData(t *testing.T) {
	t.Parallel()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte(`{"data":[{"mod_id":42,"name":"Array Shape"}]}`))
	}))
	defer server.Close()

	client := NewClient()
	client.V3BaseURL = server.URL
	result, err := client.DiscoverTrending(context.Background(), DefaultGameDomain)
	if err != nil {
		t.Fatal(err)
	}
	if len(result.Mods) != 1 || result.Mods[0].GameScopedID != 42 {
		t.Fatalf("unexpected result: %+v", result)
	}
}

func TestDiscoverUpdatedUsesRuntimeKeyWithoutLeakingIt(t *testing.T) {
	t.Parallel()
	const secret = "synthetic-runtime-key-not-a-real-token"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/games/skyrimspecialedition/mods/updated.json" || r.URL.Query().Get("period") != "1d" {
			t.Fatalf("unexpected request URL: %s", r.URL.String())
		}
		if got := r.Header.Get("APIKEY"); got != secret {
			t.Fatalf("APIKEY header not forwarded to the provider")
		}
		w.Header().Set("X-RL-Daily-Limit", "20000")
		w.Header().Set("X-RL-Daily-Remaining", "19999")
		_, _ = w.Write([]byte(`[{"mod_id":7,"latest_file_update":1720000000}]`))
	}))
	defer server.Close()

	client := NewClient()
	client.V1BaseURL = server.URL
	result, err := client.DiscoverUpdated(context.Background(), DefaultGameDomain, Period1Day, secret)
	if err != nil {
		t.Fatal(err)
	}
	if len(result.Mods) != 1 || result.Mods[0].GameScopedID != 7 || result.Mods[0].LatestFileUpdate != 1720000000 {
		t.Fatalf("unexpected updated result: %+v", result)
	}
	if result.RateLimit == nil || result.RateLimit.DailyRemaining != 19999 {
		t.Fatalf("missing rate limit metadata: %+v", result.RateLimit)
	}
	assertClosedProductionBoundary(t, result)
}

func TestDiscoverUpdatedRequiresKeyBeforeNetwork(t *testing.T) {
	t.Parallel()
	client := NewClient()
	client.V1BaseURL = "http://127.0.0.1:1"
	_, err := client.DiscoverUpdated(context.Background(), DefaultGameDomain, Period1Day, "")
	if !errors.Is(err, ErrMissingAPIKey) {
		t.Fatalf("expected ErrMissingAPIKey, got %v", err)
	}
}

func TestDiscoverUpdatedRejectsInvalidPeriodBeforeNetwork(t *testing.T) {
	t.Parallel()
	client := NewClient()
	client.V1BaseURL = "http://127.0.0.1:1"
	_, err := client.DiscoverUpdated(context.Background(), DefaultGameDomain, UpdatedPeriod("2d"), "synthetic")
	if err == nil || !strings.Contains(err.Error(), "unsupported") {
		t.Fatalf("expected invalid-period failure, got %v", err)
	}
}

func TestProviderErrorsDoNotEchoAPIKey(t *testing.T) {
	t.Parallel()
	const secret = "synthetic-runtime-key-never-echo"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusUnauthorized)
		_, _ = w.Write([]byte(`{"message":"not authorized"}`))
	}))
	defer server.Close()

	client := NewClient()
	client.V1BaseURL = server.URL
	_, err := client.DiscoverUpdated(context.Background(), DefaultGameDomain, Period1Day, secret)
	if err == nil {
		t.Fatal("expected provider error")
	}
	if strings.Contains(err.Error(), secret) {
		t.Fatalf("provider error leaked API key: %v", err)
	}
	if !strings.Contains(err.Error(), "HTTP 401") {
		t.Fatalf("unexpected provider error: %v", err)
	}
}

func TestRateLimitFailsClosed(t *testing.T) {
	t.Parallel()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusTooManyRequests)
	}))
	defer server.Close()

	client := NewClient()
	client.V1BaseURL = server.URL
	_, err := client.DiscoverUpdated(context.Background(), DefaultGameDomain, Period1Week, "synthetic")
	if !errors.Is(err, ErrRateLimited) {
		t.Fatalf("expected ErrRateLimited, got %v", err)
	}
}

func TestResponseSizeLimitFailsClosed(t *testing.T) {
	t.Parallel()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte(`{"data":{"mods":[{"game_scoped_id":1,"name":"too long"}]}}`))
	}))
	defer server.Close()

	client := NewClient()
	client.V3BaseURL = server.URL
	client.MaxResponseBytes = 8
	_, err := client.DiscoverTrending(context.Background(), DefaultGameDomain)
	if !errors.Is(err, ErrResponseTooLarge) {
		t.Fatalf("expected ErrResponseTooLarge, got %v", err)
	}
}

func TestInvalidGameDomainFailsClosed(t *testing.T) {
	t.Parallel()
	client := NewClient()
	_, err := client.DiscoverTrending(context.Background(), "skyrim special edition")
	if err == nil {
		t.Fatal("expected invalid domain error")
	}
}

func TestRedirectIsNotFollowed(t *testing.T) {
	t.Parallel()
	target := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) {
		t.Fatal("redirect target must not be reached")
	}))
	defer target.Close()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		http.Redirect(w, &http.Request{}, target.URL, http.StatusFound)
	}))
	defer server.Close()

	client := NewClient()
	client.V3BaseURL = server.URL
	_, err := client.DiscoverTrending(context.Background(), DefaultGameDomain)
	if err == nil || !strings.Contains(err.Error(), "HTTP 302") {
		t.Fatalf("expected redirect to fail closed, got %v", err)
	}
}

func assertClosedProductionBoundary(t *testing.T, result Discovery) {
	t.Helper()
	if !result.ProposalOnly {
		t.Fatal("discovery output must remain proposal-only")
	}
	if result.DownloadAuthorized || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatalf("production boundary unexpectedly opened: %+v", result)
	}
}
