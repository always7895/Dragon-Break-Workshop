package transactionpreflight

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/executiontranscript"
	"skyrimmodops/supervisor/internal/staticlayout"
)

const testDestinationID = "modops-materialization-ABCDEF0123456789"

func TestInspectAcceptsClosedReadOnlyTranscript(t *testing.T) {
	transcriptBytes, stagingRoot, destinationRoot := fixture(t)
	result, err := Inspect(transcriptBytes, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if err != nil {
		t.Fatalf("Inspect() error = %v", err)
	}
	if !result.TranscriptRevalidated || !result.ExclusiveCreationRevalidated || !result.SourceIdentitiesRechecked || !result.SourcePathResolutionValidated || !result.DestinationReadmitted || !result.DestinationRootAbsent || !result.RollbackOnFailureRequired || !result.ReadOnlyPreflight {
		t.Fatalf("expected closed read-only replay preflight: %+v", result)
	}
	if result.FilesystemWritesMade || result.DestinationCreation || result.Materialization || result.Installation || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatalf("unexpected execution authorization: %+v", result)
	}
	if result.VerifiedDirectoryCount != 2 || result.VerifiedFileCount != 1 || result.VerifiedBytes != int64(len("payload")) {
		t.Fatalf("unexpected verified counts: %+v", result)
	}
	if !validUpperHex64(result.TransactionReplayPreflightSHA256) {
		t.Fatalf("invalid replay preflight identity: %q", result.TransactionReplayPreflightSHA256)
	}
}

func TestInspectRejectsTranscriptIdentityDrift(t *testing.T) {
	transcriptBytes, stagingRoot, destinationRoot := fixture(t)
	var transcript executiontranscript.Transcript
	if err := json.Unmarshal(transcriptBytes, &transcript); err != nil {
		t.Fatal(err)
	}
	transcript.TransactionTranscriptSHA256 = upperSHA256([]byte("wrong"))
	mutated, err := json.Marshal(transcript)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Inspect(mutated, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if !errors.Is(err, ErrTranscriptIdentity) {
		t.Fatalf("expected ErrTranscriptIdentity, got %v", err)
	}
}

func TestInspectRejectsDestinationThatAppeared(t *testing.T) {
	transcriptBytes, stagingRoot, destinationRoot := fixture(t)
	if err := os.Mkdir(destinationRoot, 0o700); err != nil {
		t.Fatal(err)
	}
	_, err := Inspect(transcriptBytes, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if !errors.Is(err, ErrDestinationExists) {
		t.Fatalf("expected ErrDestinationExists, got %v", err)
	}
}

func TestInspectRejectsSourceDrift(t *testing.T) {
	transcriptBytes, stagingRoot, destinationRoot := fixture(t)
	artifactKey := repeated("A", 64)
	filename := filepath.Join(stagingRoot, artifactKey, "textures", "example.dds")
	if err := os.WriteFile(filename, []byte("changed"), 0o600); err != nil {
		t.Fatal(err)
	}
	_, err := Inspect(transcriptBytes, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func TestInspectRejectsExtraDirectoryIntent(t *testing.T) {
	transcriptBytes, stagingRoot, destinationRoot := fixture(t)
	var transcript executiontranscript.Transcript
	if err := json.Unmarshal(transcriptBytes, &transcript); err != nil {
		t.Fatal(err)
	}
	transcript.DirectoryIntents = append(transcript.DirectoryIntents, executiontranscript.DirectoryIntent{
		IntentType:   executiontranscript.IntentCreateDirectoryExclusive,
		RelativePath: "unused",
		Depth:        1,
	})
	transcript.PlannedDirectoryCount = len(transcript.DirectoryIntents)
	transcript.TransactionTranscriptSHA256 = transactionTranscriptSHA256(transcript)
	mutated, err := json.Marshal(transcript)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Inspect(mutated, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if !errors.Is(err, ErrUnsafeTranscript) {
		t.Fatalf("expected ErrUnsafeTranscript, got %v", err)
	}
}

func TestInspectRejectsVerificationLimit(t *testing.T) {
	transcriptBytes, stagingRoot, destinationRoot := fixture(t)
	_, err := Inspect(transcriptBytes, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      1,
		MaxDirectoryCount: 1,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if !errors.Is(err, ErrVerificationLimit) {
		t.Fatalf("expected ErrVerificationLimit, got %v", err)
	}
}

func fixture(t *testing.T) ([]byte, string, string) {
	t.Helper()
	root := t.TempDir()
	stagingRoot := filepath.Join(root, "staging")
	parent := filepath.Join(root, "destinations")
	if err := os.MkdirAll(stagingRoot, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(parent, 0o700); err != nil {
		t.Fatal(err)
	}
	artifactKey := repeated("A", 64)
	sourceDir := filepath.Join(stagingRoot, artifactKey, "textures")
	if err := os.MkdirAll(sourceDir, 0o700); err != nil {
		t.Fatal(err)
	}
	payload := []byte("payload")
	if err := os.WriteFile(filepath.Join(sourceDir, "example.dds"), payload, 0o600); err != nil {
		t.Fatal(err)
	}
	transcript := executiontranscript.Transcript{
		SchemaVersion:                     executiontranscript.SchemaVersion,
		Provider:                          "nexusmods",
		GameDomain:                        "skyrimspecialedition",
		MaterializationPlanDocumentSHA256: upperSHA256([]byte("plan-document")),
		ExecutionPreflightDocumentSHA256:  upperSHA256([]byte("preflight-document")),
		SourceMaterializationPlanSHA256:   upperSHA256([]byte("plan-identity")),
		SourceExecutionPreflightSHA256:    upperSHA256([]byte("preflight-identity")),
		DestinationID:                     testDestinationID,
		DirectoryIntents: []executiontranscript.DirectoryIntent{
			{IntentType: executiontranscript.IntentCreateDirectoryExclusive, RelativePath: "meshes", Depth: 1},
			{IntentType: executiontranscript.IntentCreateDirectoryExclusive, RelativePath: "meshes/actors", Depth: 2},
		},
		FileIntents: []executiontranscript.FileIntent{
			{
				IntentType:          executiontranscript.IntentCreateFileExclusive,
				CandidateID:         "candidate-1",
				GameScopedID:        1,
				FileID:              2,
				ArtifactKey:         artifactKey,
				StagingRelativeRoot: artifactKey,
				RelativePath:        "textures/example.dds",
				SizeBytes:           int64(len(payload)),
				SHA256:              upperSHA256(payload),
				Category:            "game_asset",
				HandlingClass:       "static_layout",
				TargetRelativePath:  "meshes/actors/example.nif",
				SourceOverlapClass:  staticlayout.OverlapNone,
				ResolutionDecision:  "direct",
			},
		},
		PlannedDirectoryCount:        2,
		PlannedFileCount:             1,
		PlannedBytes:                 int64(len(payload)),
		ParentBeforeChildDirectories: true,
		ExactFileIntentCoverage:      true,
		ExclusiveCreationRequired:    true,
		OverwriteAuthorized:          false,
		DestinationRootMustBeNew:     true,
		RollbackOnFailureRequired:    true,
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
	transcript.TransactionTranscriptSHA256 = transactionTranscriptSHA256(transcript)
	encoded, err := json.Marshal(transcript)
	if err != nil {
		t.Fatal(err)
	}
	return encoded, stagingRoot, filepath.Join(parent, testDestinationID)
}

func upperSHA256(data []byte) string {
	digest := sha256.Sum256(data)
	return stringsUpper(hex.EncodeToString(digest[:]))
}

func repeated(value string, count int) string {
	out := ""
	for i := 0; i < count; i++ {
		out += value
	}
	return out
}

func stringsUpper(value string) string {
	buffer := []byte(value)
	for i, b := range buffer {
		if b >= 'a' && b <= 'f' {
			buffer[i] = b - ('a' - 'A')
		}
	}
	return string(buffer)
}
