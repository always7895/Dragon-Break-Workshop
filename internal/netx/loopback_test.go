package netx

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestIsLoopbackURL(t *testing.T) {
	good := []string{"http://127.0.0.1:8080/v1/models", "http://localhost:8080", "https://[::1]:8443/v1"}
	for _, raw := range good {
		if !IsLoopbackURL(raw) {
			t.Fatalf("expected loopback URL: %s", raw)
		}
	}
	bad := []string{"https://example.com", "file:///tmp/a", "http://user@127.0.0.1:8080", "http://0.0.0.0:8080"}
	for _, raw := range bad {
		if IsLoopbackURL(raw) {
			t.Fatalf("unexpected loopback URL: %s", raw)
		}
	}
}

func TestLoopbackClientRejectsEveryRedirect(t *testing.T) {
	target := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
	}))
	defer target.Close()
	redirector := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, target.URL, http.StatusFound)
	}))
	defer redirector.Close()

	_, err := NewLoopbackClient(2 * time.Second).Get(redirector.URL)
	if err == nil || !strings.Contains(err.Error(), "redirects are prohibited") {
		t.Fatalf("redirect was not rejected: %v", err)
	}
}
