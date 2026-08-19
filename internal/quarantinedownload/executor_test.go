package quarantinedownload

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io/fs"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/downloadplan"
	"skyrimmodops/supervisor/internal/nexusresolver"
)

type fakeResolver struct {
	result       nexusresolver.Result
	err          error
	called       bool
	beforeReturn func()
}

func (f *fakeResolver) Resolve(_ context.Context, _ []byte, apiKey string) (nexusresolver.Result, error) {
	f.called = true
	if strings.TrimSpace(apiKey) == "" {
		return nexusresolver.Result{}, nexusresolver.ErrMissingAPIKey
	}
	if f.beforeReturn != nil {
		f.beforeReturn()
	}
	return f.result, f.err
}

func TestExecuteDownloadsToQuarantineAndEmitsNonSensitiveReceipt(t *testing.T) {
	payload := []byte("archive-bytes")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write(payload)
	}))
	defer server.Close()

	manifestBytes, planBytes, liveResolution := testInputs(t, []string{server.URL + "/file"})
	root := filepath.Join(t.TempDir(), "quarantine-root")
	resolver := &fakeResolver{result: liveResolution}
	executor := &Executor{Resolver: resolver, AllowLoopbackHTTPForTests: true}

	receipt, err := executor.Execute(context.Background(), manifestBytes, planBytes, "test-key", Options{QuarantineRoot: root, MaxArchiveBytes: 1024})
	if err != nil {
		t.Fatalf("Execute() error = %v", err)
	}
	if !resolver.called || receipt.SchemaVersion != SchemaVersion || !receipt.ExplicitInvocation || !receipt.ProviderCallsMade || !receipt.FilesystemWritesMade || !receipt.DownloadsCompleted {
		t.Fatalf("unexpected receipt: %+v", receipt)
	}
	if receipt.RawDownloadURLsPersisted || receipt.ArchivesExtracted || receipt.FormalProfileWrite || receipt.ModActivation || receipt.LOOTApply || receipt.LoadOrderApply || receipt.CloudAutomaticInvocation {
		t.Fatalf("safety boundary opened: %+v", receipt)
	}
	if len(receipt.Entries) != 1 || receipt.Entries[0].SizeBytes != int64(len(payload)) || receipt.Entries[0].SHA256 != sha256UpperTest(payload) {
		t.Fatalf("unexpected archive evidence: %+v", receipt.Entries)
	}
	finalPath := filepath.Join(root, filepath.FromSlash(receipt.Entries[0].FinalRelativePath))
	got, err := os.ReadFile(finalPath)
	if err != nil {
		t.Fatal(err)
	}
	if string(got) != string(payload) {
		t.Fatalf("downloaded bytes mismatch: %q", got)
	}
	encoded, err := json.Marshal(receipt)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), server.URL) || strings.Contains(string(encoded), root) {
		t.Fatalf("receipt persisted sensitive runtime location or raw URL: %s", encoded)
	}
}

func TestExecuteRejectsLinkSetDriftBeforeWritingArchive(t *testing.T) {
	serverA := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte("a")) }))
	defer serverA.Close()
	serverB := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte("b")) }))
	defer serverB.Close()

	manifestBytes, planBytes, liveResolution := testInputs(t, []string{serverA.URL + "/file"})
	liveResolution.Entries[0].URLs = []string{serverB.URL + "/file"}
	liveResolution.Entries[0].LinkSetSHA256 = hashLinkSet(liveResolution.Entries[0].URLs)
	root := filepath.Join(t.TempDir(), "quarantine-root")
	executor := &Executor{Resolver: &fakeResolver{result: liveResolution}, AllowLoopbackHTTPForTests: true}

	_, err := executor.Execute(context.Background(), manifestBytes, planBytes, "test-key", Options{QuarantineRoot: root, MaxArchiveBytes: 1024})
	if !errors.Is(err, ErrLinkSetDrift) {
		t.Fatalf("expected link-set drift failure, got %v", err)
	}
	assertNoRegularFiles(t, root)
}

func TestExecuteRollsBackEarlierArchiveWhenLaterDownloadFails(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/bad" {
			http.Error(w, "no", http.StatusBadGateway)
			return
		}
		_, _ = w.Write([]byte("good"))
	}))
	defer server.Close()

	manifest := testManifest(2)
	manifestBytes := mustJSON(t, manifest)
	liveResolution := testResolution(manifestBytes, manifest, []string{server.URL + "/good", server.URL + "/bad"})
	planBytes := buildPlanBytes(t, manifestBytes, liveResolution)
	root := filepath.Join(t.TempDir(), "quarantine-root")
	executor := &Executor{Resolver: &fakeResolver{result: liveResolution}, AllowLoopbackHTTPForTests: true}

	_, err := executor.Execute(context.Background(), manifestBytes, planBytes, "test-key", Options{QuarantineRoot: root, MaxArchiveBytes: 1024})
	if err == nil || !strings.Contains(err.Error(), "HTTP 502") {
		t.Fatalf("expected second download failure, got %v", err)
	}
	assertNoRegularFiles(t, root)
}

func TestExecuteRejectsArchiveOverLimitAndCleansPartFile(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte("0123456789"))
	}))
	defer server.Close()

	manifestBytes, planBytes, liveResolution := testInputs(t, []string{server.URL + "/file"})
	root := filepath.Join(t.TempDir(), "quarantine-root")
	executor := &Executor{Resolver: &fakeResolver{result: liveResolution}, AllowLoopbackHTTPForTests: true}

	_, err := executor.Execute(context.Background(), manifestBytes, planBytes, "test-key", Options{QuarantineRoot: root, MaxArchiveBytes: 5})
	if !errors.Is(err, ErrArchiveTooLarge) {
		t.Fatalf("expected archive limit failure, got %v", err)
	}
	assertNoRegularFiles(t, root)
}

func TestExecuteDoesNotDeleteForeignPartFileOnExclusiveCreateFailure(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte("archive"))
	}))
	defer server.Close()

	manifestBytes, planBytes, liveResolution := testInputs(t, []string{server.URL + "/file"})
	var plan downloadplan.Plan
	if err := json.Unmarshal(planBytes, &plan); err != nil {
		t.Fatal(err)
	}
	root := filepath.Join(t.TempDir(), "quarantine-root")
	foreignPath := filepath.Join(root, filepath.FromSlash(plan.Entries[0].QuarantineRelativePath))
	resolver := &fakeResolver{result: liveResolution}
	resolver.beforeReturn = func() {
		if err := os.MkdirAll(filepath.Dir(foreignPath), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(foreignPath, []byte("foreign"), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	executor := &Executor{Resolver: resolver, AllowLoopbackHTTPForTests: true}

	_, err := executor.Execute(context.Background(), manifestBytes, planBytes, "test-key", Options{QuarantineRoot: root, MaxArchiveBytes: 1024})
	if err == nil || !strings.Contains(err.Error(), "create quarantine part file") {
		t.Fatalf("expected exclusive create failure, got %v", err)
	}
	got, readErr := os.ReadFile(foreignPath)
	if readErr != nil {
		t.Fatalf("foreign part file was removed: %v", readErr)
	}
	if string(got) != "foreign" {
		t.Fatalf("foreign part file changed: %q", got)
	}
}

func TestExecuteRejectsNonEmptyQuarantineBeforeProviderCall(t *testing.T) {
	manifestBytes, planBytes, liveResolution := testInputs(t, []string{"https://example.invalid/file"})
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "existing"), []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	resolver := &fakeResolver{result: liveResolution}
	executor := &Executor{Resolver: resolver}

	_, err := executor.Execute(context.Background(), manifestBytes, planBytes, "test-key", Options{QuarantineRoot: root, MaxArchiveBytes: 1024})
	if !errors.Is(err, ErrQuarantineNotEmpty) {
		t.Fatalf("expected non-empty quarantine failure, got %v", err)
	}
	if resolver.called {
		t.Fatal("provider resolver was called before quarantine preflight passed")
	}
}

func testInputs(t *testing.T, urls []string) ([]byte, []byte, nexusresolver.Result) {
	t.Helper()
	manifest := testManifest(len(urls))
	manifestBytes := mustJSON(t, manifest)
	resolution := testResolution(manifestBytes, manifest, urls)
	return manifestBytes, buildPlanBytes(t, manifestBytes, resolution), resolution
}

func testManifest(count int) acquisitionmanifest.Result {
	entries := make([]acquisitionmanifest.Entry, 0, count)
	for i := 0; i < count; i++ {
		id := int64(i + 1)
		entries = append(entries, acquisitionmanifest.Entry{
			CandidateID:  "nexus:skyrimspecialedition:" + string(rune('0'+id)),
			GameScopedID: id,
			FileID:       100 + id,
			FileName:     "File" + string(rune('A'+i)) + ".7z",
			Version:      "1.0",
		})
	}
	return acquisitionmanifest.Result{
		SchemaVersion:       acquisitionmanifest.ResultSchemaVersion,
		Provider:            acquisitionmanifest.ProviderNexus,
		GameDomain:          "skyrimspecialedition",
		ProposalSHA256:      strings.Repeat("A", 64),
		FileSelectionSHA256: strings.Repeat("B", 64),
		Entries:             entries,
		ProposalOnly:        true,
	}
}

func testResolution(manifestBytes []byte, manifest acquisitionmanifest.Result, urls []string) nexusresolver.Result {
	entries := make([]nexusresolver.Entry, 0, len(manifest.Entries))
	for i, item := range manifest.Entries {
		linkSet := []string{urls[i]}
		entries = append(entries, nexusresolver.Entry{
			CandidateID:   item.CandidateID,
			GameScopedID:  item.GameScopedID,
			FileID:        item.FileID,
			LinkCount:     len(linkSet),
			LinkSetSHA256: hashLinkSet(linkSet),
			URLs:          linkSet,
		})
	}
	return nexusresolver.Result{
		SchemaVersion:             nexusresolver.SchemaVersion,
		Provider:                  acquisitionmanifest.ProviderNexus,
		GameDomain:                manifest.GameDomain,
		AcquisitionManifestSHA256: sha256UpperTest(manifestBytes),
		Entries:                   entries,
		ProposalOnly:              true,
		ProviderCallsMade:         true,
		EphemeralLinksResolved:    true,
	}
}

func buildPlanBytes(t *testing.T, manifestBytes []byte, live nexusresolver.Result) []byte {
	t.Helper()
	receipt := live
	receipt.Entries = append([]nexusresolver.Entry(nil), live.Entries...)
	for i := range receipt.Entries {
		receipt.Entries[i].URLs = nil
	}
	resolutionBytes := mustJSON(t, receipt)
	plan, err := downloadplan.Build(manifestBytes, resolutionBytes)
	if err != nil {
		t.Fatal(err)
	}
	return mustJSON(t, plan)
}

func assertNoRegularFiles(t *testing.T, root string) {
	t.Helper()
	_ = filepath.WalkDir(root, func(_ string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if d.Type().IsRegular() {
			t.Fatalf("rollback left regular file %q", d.Name())
		}
		return nil
	})
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func sha256UpperTest(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
