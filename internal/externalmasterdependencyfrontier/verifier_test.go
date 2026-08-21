package externalmasterdependencyfrontier

import (
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmasterrequirements"
	"skyrimmodops/supervisor/internal/externalmastersourceverify"
)

func TestInspectBuildsTransitiveFrontier(t *testing.T) {
	root := t.TempDir()
	source, _ := makeFixture(t, root, map[string][]string{
		"A.esm": {"Skyrim.esm", "B.esm", "Missing.esm"},
		"B.esm": {"Skyrim.esm"},
	})
	got, err := Inspect(source, testOptions(root))
	if err != nil {
		t.Fatalf("Inspect() error = %v", err)
	}
	if got.DependencyClosureComplete {
		t.Fatal("expected incomplete dependency closure")
	}
	if got.TransitiveFrontierMasterCount != 1 || len(got.TransitiveFrontier) != 1 || got.TransitiveFrontier[0].Name != "Missing.esm" {
		t.Fatalf("unexpected frontier: %#v", got.TransitiveFrontier)
	}
	if got.PlatformMasterReferenceCount != 2 || got.VerifiedExternalReferenceCount != 1 || got.UnresolvedTransitiveReferenceCount != 1 {
		t.Fatalf("unexpected reference counts: %#v", got)
	}
	if got.FilesystemWritesMade || got.ExternalMasterResolutionAuthorized || got.LoadOrderPlanning || got.Installation {
		t.Fatal("development safety boundary opened")
	}
}

func TestInspectClosureComplete(t *testing.T) {
	root := t.TempDir()
	source, _ := makeFixture(t, root, map[string][]string{
		"A.esm": {"Skyrim.esm", "B.esm"},
		"B.esm": {"Skyrim.esm"},
	})
	got, err := Inspect(source, testOptions(root))
	if err != nil {
		t.Fatalf("Inspect() error = %v", err)
	}
	if !got.DependencyClosureComplete || len(got.TransitiveFrontier) != 0 {
		t.Fatalf("expected closed dependency set: %#v", got.TransitiveFrontier)
	}
}

func TestInspectRejectsExternalCycle(t *testing.T) {
	root := t.TempDir()
	source, _ := makeFixture(t, root, map[string][]string{
		"A.esm": {"B.esm"},
		"B.esm": {"A.esm"},
	})
	if _, err := Inspect(source, testOptions(root)); !errorsIs(err, ErrDependencyCycle) {
		t.Fatalf("expected dependency cycle, got %v", err)
	}
}

func TestInspectRejectsSourceDrift(t *testing.T) {
	root := t.TempDir()
	source, files := makeFixture(t, root, map[string][]string{
		"A.esm": {"Skyrim.esm"},
		"B.esm": {"Skyrim.esm"},
	})
	data, err := os.ReadFile(files["A.esm"])
	if err != nil {
		t.Fatal(err)
	}
	data[len(data)-1] ^= 0x01
	if err := os.WriteFile(files["A.esm"], data, 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Inspect(source, testOptions(root)); !errorsIs(err, ErrSourceIdentity) {
		t.Fatalf("expected source identity failure, got %v", err)
	}
}

func makeFixture(t *testing.T, root string, dependencies map[string][]string) ([]byte, map[string]string) {
	t.Helper()
	artifactA := strings.Repeat("A", 64)
	artifactB := strings.Repeat("B", 64)
	masters := []struct {
		name      string
		artifact  string
		candidate string
	}{
		{name: "A.esm", artifact: artifactA, candidate: "candidate-a"},
		{name: "B.esm", artifact: artifactB, candidate: "candidate-b"},
	}
	verified := make([]externalmastersourceverify.VerifiedSource, 0, len(masters))
	files := make(map[string]string)
	var total int64
	for _, item := range masters {
		data := pluginBytes(dependencies[item.name])
		dir := filepath.Join(root, item.artifact)
		if err := os.MkdirAll(dir, 0o700); err != nil {
			t.Fatal(err)
		}
		full := filepath.Join(dir, item.name)
		if err := os.WriteFile(full, data, 0o600); err != nil {
			t.Fatal(err)
		}
		files[item.name] = full
		digest := sha256.Sum256(data)
		verified = append(verified, externalmastersourceverify.VerifiedSource{
			MasterName: item.name, ReferencedBy: []string{"Data/Main.esp"}, ReferenceCount: 1,
			CandidateID: item.candidate, ArtifactKey: item.artifact, RelativePath: item.name,
			SizeBytes: int64(len(data)), SHA256: strings.ToUpper(hex.EncodeToString(digest[:])), SourceBytesVerified: true,
		})
		total += int64(len(data))
	}
	doc := externalmastersourceverify.Document{
		SchemaVersion: externalmastersourceverify.SchemaVersion, Provider: "nexusmods", GameDomain: "skyrimspecialedition",
		SourceBindingDocumentSHA256: strings.Repeat("C", 64), SourceExternalMasterSourceBindingSHA256: strings.Repeat("D", 64),
		SourceExternalMasterRequirementsSHA256: strings.Repeat("E", 64), SourcePluginDependencySurfaceSHA256: strings.Repeat("F", 64),
		DestinationID:           "modops-dev-0123456789abcdef0123456789abcdef",
		PlatformRequirements:    []externalmasterrequirements.MasterRequirement{{Name: "Skyrim.esm", ReferencedBy: []string{"Data/Main.esp"}, ReferenceCount: 1}},
		VerifiedExternalMasters: verified, ExpectedPlatformMasterCount: 1, ExpectedExternalMasterCount: 2, VerifiedExternalMasterCount: 2,
		ExternalMasterReferenceCount: 2, VerifiedSourceBytes: total, ExactBoundSourceCoverageVerified: true, StagedSourceBytesVerified: true,
		SourcePathResolutionValidated: true, SourceSymlinksAndSpecialFilesRejected: true, DependencySetAdmissible: true,
		ExternalMasterResolutionAuthorized: false, ExternalMasterSourceVerificationSHA256: strings.Repeat("1", 64), ReadOnlyVerification: true,
		FilesystemReadsMade: true, FilesystemWritesMade: false, ProviderCallsMade: false, NetworkCallsMade: false,
		Installation: false, FormalProfileWrite: false, ModActivation: false, LOOTApply: false, LoadOrderPlanning: false, LoadOrderApply: false,
		RuntimeSupervisorIntegration: false, CloudAutomaticInvocation: false, ProductionScopeIncluded: false, DevelopmentOnly: true,
	}
	encoded, err := json.Marshal(doc)
	if err != nil {
		t.Fatal(err)
	}
	return encoded, files
}

func pluginBytes(masters []string) []byte {
	payload := make([]byte, 0)
	for _, master := range masters {
		data := append([]byte(master), 0)
		sub := make([]byte, 6+len(data))
		copy(sub[:4], []byte("MAST"))
		binary.LittleEndian.PutUint16(sub[4:6], uint16(len(data)))
		copy(sub[6:], data)
		payload = append(payload, sub...)
	}
	record := make([]byte, 24+len(payload))
	copy(record[:4], []byte("TES4"))
	binary.LittleEndian.PutUint32(record[4:8], uint32(len(payload)))
	copy(record[24:], payload)
	return record
}

func testOptions(root string) Options {
	return Options{
		StagingRoot: root, MaxExternalMasters: 16, MaxMasterBytes: 1 << 20, MaxTotalMasterBytes: 8 << 20,
		MaxTES4HeaderBytes: 1 << 20, MaxMastersPerPlugin: 64, MaxFrontierMasters: 64, MaxMasterReferences: 256,
	}
}

func errorsIs(err, target error) bool {
	for err != nil {
		if err == target {
			return true
		}
		type unwrapper interface{ Unwrap() error }
		u, ok := err.(unwrapper)
		if !ok {
			return false
		}
		err = u.Unwrap()
	}
	return false
}
