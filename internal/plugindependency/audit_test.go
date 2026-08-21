package plugindependency

import (
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/materializedaudit"
	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/stagedcontent"
)

const testDestinationID = "modops-dev-0123456789abcdef0123456789abcdef"

func TestInspectInventoriesInternalAndExternalMasters(t *testing.T) {
	root := newDestination(t)
	local := pluginBytes()
	main := pluginBytes("Skyrim.esm", "Local.esm")
	writePlugin(t, root, "Local.esm", local)
	writePlugin(t, root, "Example.esp", main)

	audit := runtimeAudit([]materializedaudit.FileAudit{
		pluginAudit("Local.esm", local),
		pluginAudit("Example.esp", main),
	})
	surface, err := Inspect(mustJSON(t, audit), defaultOptions(root))
	if err != nil {
		t.Fatalf("Inspect() error = %v", err)
	}
	if surface.VerifiedPluginCount != 2 || surface.TotalMasterReferenceCount != 2 || surface.InternalMasterReferenceCount != 1 || surface.ExternalMasterReferenceCount != 1 {
		t.Fatalf("unexpected aggregate counts: %+v", surface)
	}
	var example PluginDependency
	for _, plugin := range surface.Plugins {
		if plugin.PluginName == "Example.esp" {
			example = plugin
		}
	}
	if len(example.Masters) != 2 {
		t.Fatalf("Example.esp masters = %d, want 2", len(example.Masters))
	}
	if example.Masters[0].Name != "Skyrim.esm" || example.Masters[0].Internal {
		t.Fatalf("first master = %+v, want external Skyrim.esm", example.Masters[0])
	}
	if example.Masters[1].Name != "Local.esm" || !example.Masters[1].Internal || example.Masters[1].ResolvedTargetRelativePath != "Local.esm" {
		t.Fatalf("second master = %+v, want resolved Local.esm", example.Masters[1])
	}
	if surface.Installation || surface.ModActivation || surface.LOOTApply || surface.LoadOrderPlanning || surface.LoadOrderApply || surface.FilesystemWritesMade || !surface.ReadOnlyAudit || !surface.DevelopmentOnly {
		t.Fatalf("safety boundary opened: %+v", surface)
	}
}

func TestInspectFailsClosedOnMalformedTES4Header(t *testing.T) {
	root := newDestination(t)
	plugin := pluginBytes("Skyrim.esm")
	copy(plugin[:4], []byte("FAIL"))
	writePlugin(t, root, "Broken.esp", plugin)
	audit := runtimeAudit([]materializedaudit.FileAudit{pluginAudit("Broken.esp", plugin)})
	_, err := Inspect(mustJSON(t, audit), defaultOptions(root))
	if !errors.Is(err, ErrPluginIdentityDrift) || !strings.Contains(err.Error(), ErrPluginFormat.Error()) {
		t.Fatalf("Inspect() error = %v, want plugin format failure", err)
	}
}

func TestInspectRejectsAmbiguousPluginBasenames(t *testing.T) {
	root := newDestination(t)
	plugin := pluginBytes()
	audit := runtimeAudit([]materializedaudit.FileAudit{
		pluginAudit("one/Same.esp", plugin),
		pluginAudit("two/same.ESP", plugin),
	})
	_, err := Inspect(mustJSON(t, audit), defaultOptions(root))
	if !errors.Is(err, ErrDependencyAmbiguity) {
		t.Fatalf("Inspect() error = %v, want ErrDependencyAmbiguity", err)
	}
}

func TestInspectRejectsInternalDependencyCycle(t *testing.T) {
	root := newDestination(t)
	a := pluginBytes("B.esm")
	b := pluginBytes("A.esp")
	writePlugin(t, root, "A.esp", a)
	writePlugin(t, root, "B.esm", b)
	audit := runtimeAudit([]materializedaudit.FileAudit{
		pluginAudit("A.esp", a),
		pluginAudit("B.esm", b),
	})
	_, err := Inspect(mustJSON(t, audit), defaultOptions(root))
	if !errors.Is(err, ErrDependencyCycle) {
		t.Fatalf("Inspect() error = %v, want ErrDependencyCycle", err)
	}
}

func TestInspectRejectsDuplicateMasterReference(t *testing.T) {
	root := newDestination(t)
	plugin := pluginBytes("Skyrim.esm", "SKYRIM.ESM")
	writePlugin(t, root, "Duplicate.esp", plugin)
	audit := runtimeAudit([]materializedaudit.FileAudit{pluginAudit("Duplicate.esp", plugin)})
	_, err := Inspect(mustJSON(t, audit), defaultOptions(root))
	if !errors.Is(err, ErrPluginIdentityDrift) || !strings.Contains(err.Error(), ErrDependencyAmbiguity.Error()) {
		t.Fatalf("Inspect() error = %v, want duplicate master failure", err)
	}
}

func TestInspectRejectsPluginHashDrift(t *testing.T) {
	root := newDestination(t)
	original := pluginBytes("Skyrim.esm")
	mutated := append([]byte(nil), original...)
	mutated[len(mutated)-1] ^= 1
	writePlugin(t, root, "Drift.esp", mutated)
	audit := runtimeAudit([]materializedaudit.FileAudit{pluginAudit("Drift.esp", original)})
	_, err := Inspect(mustJSON(t, audit), defaultOptions(root))
	if !errors.Is(err, ErrPluginIdentityDrift) {
		t.Fatalf("Inspect() error = %v, want ErrPluginIdentityDrift", err)
	}
}

func defaultOptions(root string) Options {
	return Options{
		DestinationRoot:     root,
		MaxPluginCount:      128,
		MaxPluginBytes:      16 << 20,
		MaxTotalPluginBytes: 64 << 20,
		MaxTES4HeaderBytes:  1 << 20,
		MaxMastersPerPlugin: 255,
	}
}

func newDestination(t *testing.T) string {
	t.Helper()
	root := filepath.Join(t.TempDir(), testDestinationID)
	if err := os.Mkdir(root, 0o700); err != nil {
		t.Fatal(err)
	}
	return root
}

func writePlugin(t *testing.T, root, relative string, data []byte) {
	t.Helper()
	full := filepath.Join(root, filepath.FromSlash(relative))
	if err := os.MkdirAll(filepath.Dir(full), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(full, data, 0o600); err != nil {
		t.Fatal(err)
	}
}

func pluginBytes(masters ...string) []byte {
	payload := subrecord("HEDR", make([]byte, 12))
	for _, master := range masters {
		payload = append(payload, subrecord("MAST", append([]byte(master), 0))...)
		payload = append(payload, subrecord("DATA", make([]byte, 8))...)
	}
	header := make([]byte, 24)
	copy(header[:4], []byte("TES4"))
	binary.LittleEndian.PutUint32(header[4:8], uint32(len(payload)))
	return append(header, payload...)
}

func subrecord(name string, data []byte) []byte {
	out := make([]byte, 6+len(data))
	copy(out[:4], []byte(name))
	binary.LittleEndian.PutUint16(out[4:6], uint16(len(data)))
	copy(out[6:], data)
	return out
}

func pluginAudit(relative string, data []byte) materializedaudit.FileAudit {
	return materializedaudit.FileAudit{
		TargetRelativePath:      relative,
		SizeBytes:               int64(len(data)),
		SHA256:                  hashBytes(data),
		SourceCategory:          stagedcontent.CategoryGamePlugin,
		SourceHandlingClass:     payloadadmission.HandlingStaticData,
		ObservedCategory:        stagedcontent.CategoryGamePlugin,
		PEMagicPresent:          false,
		ExecutableExtension:     false,
		CategoryConcordant:      true,
		NativePEReviewInherited: false,
	}
}

func runtimeAudit(files []materializedaudit.FileAudit) materializedaudit.Audit {
	var total int64
	for _, file := range files {
		total += file.SizeBytes
	}
	return materializedaudit.Audit{
		SchemaVersion:                           materializedaudit.SchemaVersion,
		Provider:                                "nexusmods",
		GameDomain:                              "skyrimspecialedition",
		ExecutionTranscriptDocumentSHA256:       strings.Repeat("A", 64),
		MaterializedDestinationSealDocSHA256:    strings.Repeat("B", 64),
		SourceTransactionTranscriptSHA256:       strings.Repeat("C", 64),
		SourceMaterializedDestinationSealSHA256: strings.Repeat("D", 64),
		DestinationID:                           testDestinationID,
		Files:                                   files,
		VerifiedDirectoryCount:                  0,
		VerifiedFileCount:                       len(files),
		VerifiedBytes:                           total,
		NativePEFileCount:                       0,
		AllTargetCategoriesConcordant:           true,
		ExecutableSurfaceReviewed:               true,
		ExactDestinationCoverageRechecked:       true,
		FileIdentityRechecked:                   true,
		TargetPathSemanticsChecked:              true,
		PEMagicChecked:                          true,
		ExecutableExtensionConsistencyChecked:   true,
		RuntimeSurfaceAuditSHA256:               strings.Repeat("E", 64),
		ReadOnlyAudit:                           true,
		FilesystemReadsMade:                     true,
		FilesystemWritesMade:                    false,
		ProviderCallsMade:                       false,
		NetworkCallsMade:                        false,
		Installation:                            false,
		FormalProfileWrite:                      false,
		ModActivation:                           false,
		LOOTApply:                               false,
		LoadOrderApply:                          false,
		RuntimeSupervisorIntegration:            false,
		CloudAutomaticInvocation:                false,
		ProductionScopeIncluded:                 false,
		DevelopmentOnly:                         true,
	}
}

func hashBytes(data []byte) string {
	digest := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(digest[:]))
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}
