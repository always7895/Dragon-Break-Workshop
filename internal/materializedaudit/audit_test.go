package materializedaudit

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/executiontranscript"
	"skyrimmodops/supervisor/internal/materializationverify"
	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/stagedcontent"
)

const testDestinationID = "modops-materialization-0123456789ABCDEF"

type fixture struct {
	root            string
	transcriptBytes []byte
	sealBytes       []byte
	options         Options
}

func TestInspectAcceptsConcordantStaticAsset(t *testing.T) {
	fx := makeFixture(t, "textures/example.dds", stagedcontent.CategoryGameAsset, payloadadmission.HandlingStaticData, []byte("dds-static-payload"))

	audit, err := Inspect(fx.transcriptBytes, fx.sealBytes, fx.options)
	if err != nil {
		t.Fatalf("Inspect() error = %v", err)
	}
	if !audit.AllTargetCategoriesConcordant || !audit.ExecutableSurfaceReviewed || !audit.ExactDestinationCoverageRechecked || !audit.ReadOnlyAudit {
		t.Fatalf("unexpected audit safety flags: %+v", audit)
	}
	if audit.NativePEFileCount != 0 || audit.VerifiedFileCount != 1 || len(audit.Files) != 1 {
		t.Fatalf("unexpected audit counts: %+v", audit)
	}
	if audit.Files[0].ObservedCategory != stagedcontent.CategoryGameAsset || !audit.Files[0].CategoryConcordant {
		t.Fatalf("unexpected file audit: %+v", audit.Files[0])
	}
}

func TestInspectAcceptsReviewedNativePE(t *testing.T) {
	fx := makeFixture(t, "SKSE/Plugins/example.dll", stagedcontent.CategoryNativePE, payloadadmission.HandlingNativePEReviewed, []byte{'M', 'Z', 0x00, 0x01, 0x02})

	audit, err := Inspect(fx.transcriptBytes, fx.sealBytes, fx.options)
	if err != nil {
		t.Fatalf("Inspect() error = %v", err)
	}
	if audit.NativePEFileCount != 1 || !audit.Files[0].PEMagicPresent || !audit.Files[0].ExecutableExtension || !audit.Files[0].NativePEReviewInherited {
		t.Fatalf("native PE review not preserved: %+v", audit.Files[0])
	}
}

func TestInspectRejectsTargetCategoryDrift(t *testing.T) {
	fx := makeFixture(t, "DataPlugin.esp", stagedcontent.CategoryConfigMetadata, payloadadmission.HandlingStaticData, []byte("not-a-plugin"))

	_, err := Inspect(fx.transcriptBytes, fx.sealBytes, fx.options)
	if !errors.Is(err, ErrRuntimeCategoryDrift) {
		t.Fatalf("Inspect() error = %v, want ErrRuntimeCategoryDrift", err)
	}
}

func TestInspectRejectsExecutableExtensionWithoutPEMagic(t *testing.T) {
	fx := makeFixture(t, "SKSE/Plugins/example.dll", stagedcontent.CategoryNativePE, payloadadmission.HandlingNativePEReviewed, []byte("not-pe"))

	_, err := Inspect(fx.transcriptBytes, fx.sealBytes, fx.options)
	if !errors.Is(err, ErrExecutableMagicMismatch) {
		t.Fatalf("Inspect() error = %v, want ErrExecutableMagicMismatch", err)
	}
}

func TestInspectRejectsDisguisedPE(t *testing.T) {
	fx := makeFixture(t, "docs/readme.txt", stagedcontent.CategoryDocumentation, payloadadmission.HandlingStaticData, []byte{'M', 'Z', 0x00, 0x01})

	_, err := Inspect(fx.transcriptBytes, fx.sealBytes, fx.options)
	if !errors.Is(err, ErrRuntimeCategoryDrift) {
		t.Fatalf("Inspect() error = %v, want ErrRuntimeCategoryDrift", err)
	}
}

func TestInspectRejectsUnexpectedDestinationEntry(t *testing.T) {
	fx := makeFixture(t, "textures/example.dds", stagedcontent.CategoryGameAsset, payloadadmission.HandlingStaticData, []byte("dds-static-payload"))
	if err := os.WriteFile(filepath.Join(fx.root, "unexpected.txt"), []byte("unexpected"), 0o600); err != nil {
		t.Fatal(err)
	}

	_, err := Inspect(fx.transcriptBytes, fx.sealBytes, fx.options)
	if !errors.Is(err, ErrUnexpectedDestination) {
		t.Fatalf("Inspect() error = %v, want ErrUnexpectedDestination", err)
	}
}

func TestInspectRejectsUnsupportedSourceHandling(t *testing.T) {
	fx := makeFixture(t, "tools/install.ps1", stagedcontent.CategoryHostScript, payloadadmission.HandlingHostExecutionUnsupported, []byte("Write-Host blocked"))

	_, err := Inspect(fx.transcriptBytes, fx.sealBytes, fx.options)
	if !errors.Is(err, ErrUnsafeTranscript) {
		t.Fatalf("Inspect() error = %v, want ErrUnsafeTranscript", err)
	}
}

func makeFixture(t *testing.T, target, category, handling string, content []byte) fixture {
	t.Helper()
	parent := t.TempDir()
	root := filepath.Join(parent, testDestinationID)
	if err := os.Mkdir(root, 0o700); err != nil {
		t.Fatal(err)
	}
	full := filepath.Join(root, filepath.FromSlash(target))
	if err := os.MkdirAll(filepath.Dir(full), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(full, content, 0o600); err != nil {
		t.Fatal(err)
	}
	digest := sha256.Sum256(content)
	sha := strings.ToUpper(hex.EncodeToString(digest[:]))

	dirs := directoryIntents(target)
	transcript := executiontranscript.Transcript{
		SchemaVersion:                executiontranscript.SchemaVersion,
		Provider:                     "nexusmods",
		GameDomain:                   "skyrimspecialedition",
		DestinationID:                testDestinationID,
		DirectoryIntents:             dirs,
		FileIntents:                  []executiontranscript.FileIntent{{
			IntentType:          executiontranscript.IntentCreateFileExclusive,
			CandidateID:         "candidate-1",
			GameScopedID:        1,
			FileID:              2,
			ArtifactKey:         strings.Repeat("A", 64),
			StagingRelativeRoot: strings.Repeat("A", 64),
			RelativePath:        "source/file.bin",
			SizeBytes:           int64(len(content)),
			SHA256:              sha,
			Category:            category,
			HandlingClass:       handling,
			TargetRelativePath:  target,
			SourceOverlapClass:  "none",
			ResolutionDecision:  "direct",
		}},
		PlannedDirectoryCount:        len(dirs),
		PlannedFileCount:             1,
		PlannedBytes:                 int64(len(content)),
		ParentBeforeChildDirectories: true,
		ExactFileIntentCoverage:      true,
		ExclusiveCreationRequired:    true,
		OverwriteAuthorized:          false,
		DestinationRootMustBeNew:     true,
		RollbackOnFailureRequired:    true,
		TransactionTranscriptSHA256:  strings.Repeat("B", 64),
		PlanningOnly:                 true,
		FilesystemReadsMade:          false,
		FilesystemWritesMade:         false,
		ProviderCallsMade:            false,
		NetworkCallsMade:             false,
		Installation:                 false,
		FormalProfileWrite:           false,
		ModActivation:                false,
		LOOTApply:                    false,
		LoadOrderApply:               false,
		CloudAutomaticInvocation:     false,
	}
	transcriptBytes, err := json.Marshal(transcript)
	if err != nil {
		t.Fatal(err)
	}
	transcriptDigest := sha256.Sum256(transcriptBytes)
	seal := materializationverify.Seal{
		SchemaVersion:                       materializationverify.SchemaVersion,
		Provider:                            transcript.Provider,
		GameDomain:                          transcript.GameDomain,
		ExecutionTranscriptDocumentSHA256:   strings.ToUpper(hex.EncodeToString(transcriptDigest[:])),
		SourceTransactionTranscriptSHA256:   transcript.TransactionTranscriptSHA256,
		DestinationID:                       testDestinationID,
		VerifiedDirectoryCount:              len(dirs),
		VerifiedFileCount:                   1,
		VerifiedBytes:                       int64(len(content)),
		DestinationTreeSHA256:               strings.Repeat("C", 64),
		MaterializedDestinationSealSHA256:   strings.Repeat("D", 64),
		TranscriptRevalidated:               true,
		ReplayPreflightRevalidated:          true,
		MaterializationReceiptRevalidated:   true,
		ExactDestinationCoverageVerified:    true,
		DestinationIdentitiesRechecked:      true,
		DestinationPathResolutionValidated:  true,
		SymlinksAndSpecialEntriesRejected:   true,
		ReadOnlyVerification:                true,
		FilesystemReadsMade:                 true,
		FilesystemWritesMade:                false,
		ProviderCallsMade:                   false,
		NetworkCallsMade:                    false,
		Installation:                        false,
		FormalProfileWrite:                  false,
		ModActivation:                       false,
		LOOTApply:                            false,
		LoadOrderApply:                       false,
		CloudAutomaticInvocation:             false,
		ProductionScopeIncluded:              false,
		DevelopmentOnly:                      true,
	}
	sealBytes, err := json.Marshal(seal)
	if err != nil {
		t.Fatal(err)
	}
	return fixture{
		root:            root,
		transcriptBytes: transcriptBytes,
		sealBytes:       sealBytes,
		options: Options{
			DestinationRoot:   root,
			DestinationID:     testDestinationID,
			MaxFileCount:      16,
			MaxDirectoryCount: 16,
			MaxFileBytes:      1 << 20,
			MaxTotalBytes:     1 << 20,
		},
	}
}

func directoryIntents(target string) []executiontranscript.DirectoryIntent {
	dir := filepath.ToSlash(filepath.Dir(target))
	if dir == "." {
		return nil
	}
	parts := strings.Split(dir, "/")
	out := make([]executiontranscript.DirectoryIntent, 0, len(parts))
	for i := range parts {
		rel := strings.Join(parts[:i+1], "/")
		out = append(out, executiontranscript.DirectoryIntent{
			IntentType:   executiontranscript.IntentCreateDirectoryExclusive,
			RelativePath: rel,
			Depth:        i + 1,
		})
	}
	return out
}
