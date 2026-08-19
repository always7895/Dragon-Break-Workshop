package downloadplan

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/nexusresolver"
)

func TestBuildImmutableQuarantineDownloadPlan(t *testing.T) {
	manifestBytes, resolutionBytes := validInputs(t)
	plan, err := Build(manifestBytes, resolutionBytes)
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if plan.SchemaVersion != SchemaVersion || plan.Provider != acquisitionmanifest.ProviderNexus || plan.GameDomain != "skyrimspecialedition" {
		t.Fatalf("unexpected plan identity: %+v", plan)
	}
	if len(plan.Entries) != 2 {
		t.Fatalf("entry count = %d, want 2", len(plan.Entries))
	}
	if plan.Entries[0].CandidateID != "nexus:skyrimspecialedition:10" || plan.Entries[1].CandidateID != "nexus:skyrimspecialedition:20" {
		t.Fatalf("entries not deterministically sorted: %+v", plan.Entries)
	}
	for _, entry := range plan.Entries {
		if len(entry.ArtifactKey) != 64 || strings.Contains(entry.QuarantineRelativePath, "..") || strings.Contains(entry.FinalRelativePath, "..") {
			t.Fatalf("unsafe derived path identity: %+v", entry)
		}
		if !strings.HasPrefix(entry.QuarantineRelativePath, "quarantine/") || !strings.HasSuffix(entry.QuarantineRelativePath, ".part") {
			t.Fatalf("unexpected quarantine path %q", entry.QuarantineRelativePath)
		}
		if !strings.HasPrefix(entry.FinalRelativePath, "quarantine/") || !strings.HasSuffix(entry.FinalRelativePath, ".archive") {
			t.Fatalf("unexpected final path %q", entry.FinalRelativePath)
		}
	}
	if !plan.PlanOnly || plan.ProviderCallsMade || plan.RawDownloadURLsPresent || plan.FilesystemWritesAuthorized || plan.DownloadAuthorized || plan.FormalProfileWrite || plan.ModActivation || plan.LOOTApply || plan.LoadOrderApply || plan.CloudAutomaticInvocation {
		t.Fatalf("safety boundary opened: %+v", plan)
	}
}

func TestBuildRejectsManifestHashDrift(t *testing.T) {
	manifestBytes, resolutionBytes := validInputs(t)
	var resolution nexusresolver.Result
	if err := json.Unmarshal(resolutionBytes, &resolution); err != nil {
		t.Fatal(err)
	}
	resolution.AcquisitionManifestSHA256 = strings.Repeat("A", 64)
	resolutionBytes, _ = json.Marshal(resolution)
	if _, err := Build(manifestBytes, resolutionBytes); err == nil {
		t.Fatal("Build() accepted link-resolution manifest hash drift")
	}
}

func TestBuildRejectsIncompleteCoverage(t *testing.T) {
	manifestBytes, resolutionBytes := validInputs(t)
	var resolution nexusresolver.Result
	if err := json.Unmarshal(resolutionBytes, &resolution); err != nil {
		t.Fatal(err)
	}
	resolution.Entries = resolution.Entries[:1]
	resolutionBytes, _ = json.Marshal(resolution)
	if _, err := Build(manifestBytes, resolutionBytes); err == nil {
		t.Fatal("Build() accepted incomplete resolution coverage")
	}
}

func TestBuildRejectsOpenResolutionBoundary(t *testing.T) {
	manifestBytes, resolutionBytes := validInputs(t)
	var resolution nexusresolver.Result
	if err := json.Unmarshal(resolutionBytes, &resolution); err != nil {
		t.Fatal(err)
	}
	resolution.DownloadAuthorized = true
	resolutionBytes, _ = json.Marshal(resolution)
	if _, err := Build(manifestBytes, resolutionBytes); err == nil {
		t.Fatal("Build() accepted open download authorization")
	}
}

func TestBuildRejectsSerializedRawURLs(t *testing.T) {
	manifestBytes, resolutionBytes := validInputs(t)
	needle := []byte(`"link_count":2`)
	replacement := []byte(`"urls":["https://example.invalid/private"],"link_count":2`)
	resolutionBytes = bytes.Replace(resolutionBytes, needle, replacement, 1)
	if bytes.Equal(resolutionBytes, bytes.Replace(resolutionBytes, replacement, needle, 1)) {
		t.Fatal("failed to inject raw URL fixture")
	}
	if _, err := Build(manifestBytes, resolutionBytes); err == nil {
		t.Fatal("Build() accepted serialized raw download URLs")
	}
}

func validInputs(t *testing.T) ([]byte, []byte) {
	t.Helper()
	manifest := acquisitionmanifest.Result{
		SchemaVersion:       acquisitionmanifest.ResultSchemaVersion,
		Provider:            acquisitionmanifest.ProviderNexus,
		GameDomain:          "skyrimspecialedition",
		ProposalSHA256:      strings.Repeat("1", 64),
		FileSelectionSHA256: strings.Repeat("2", 64),
		Entries: []acquisitionmanifest.Entry{
			{CandidateID: "nexus:skyrimspecialedition:20", GameScopedID: 20, FileID: 200, FileName: "Second Archive.7z", Version: "2.0"},
			{CandidateID: "nexus:skyrimspecialedition:10", GameScopedID: 10, FileID: 100, FileName: "First Archive.zip", Version: "1.0"},
		},
		ProposalOnly: true,
	}
	manifestBytes, err := json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	resolution := nexusresolver.Result{
		SchemaVersion:             nexusresolver.SchemaVersion,
		Provider:                  acquisitionmanifest.ProviderNexus,
		GameDomain:                manifest.GameDomain,
		AcquisitionManifestSHA256: shaUpper(manifestBytes),
		Entries: []nexusresolver.Entry{
			{CandidateID: "nexus:skyrimspecialedition:10", GameScopedID: 10, FileID: 100, LinkCount: 2, LinkSetSHA256: strings.Repeat("A", 64)},
			{CandidateID: "nexus:skyrimspecialedition:20", GameScopedID: 20, FileID: 200, LinkCount: 1, LinkSetSHA256: strings.Repeat("B", 64)},
		},
		ProposalOnly:           true,
		ProviderCallsMade:      true,
		EphemeralLinksResolved: true,
	}
	resolutionBytes, err := json.Marshal(resolution)
	if err != nil {
		t.Fatal(err)
	}
	return manifestBytes, resolutionBytes
}

func shaUpper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
