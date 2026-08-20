package materializeexec

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/executiontranscript"
	"skyrimmodops/supervisor/internal/staticlayout"
	"skyrimmodops/supervisor/internal/transactionpreflight"
)

const testDestinationID = "modops-materialization-ABCDEF0123456789"

func TestExecuteMaterializesExclusiveTree(t *testing.T) {
	transcriptBytes, preflightBytes, stagingRoot, destinationRoot := fixture(t)
	receipt, err := Execute(transcriptBytes, preflightBytes, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if err != nil {
		t.Fatalf("Execute() error = %v", err)
	}
	if !receipt.ReplayPreflightRevalidated || !receipt.ExclusiveCreationEnforced || receipt.OverwriteAuthorized || !receipt.RollbackOnFailureEnforced || !receipt.SourceIdentitiesRechecked || !receipt.DestinationIdentitiesRechecked || !receipt.DestinationCreated || !receipt.MaterializationPerformed || !receipt.FilesystemReadsMade || !receipt.FilesystemWritesMade || !receipt.DevelopmentOnly || receipt.ProductionScopeIncluded {
		t.Fatalf("unexpected materialization receipt: %+v", receipt)
	}
	if receipt.Installation || receipt.FormalProfileWrite || receipt.ModActivation || receipt.LOOTApply || receipt.LoadOrderApply || receipt.CloudAutomaticInvocation || receipt.ProviderCallsMade || receipt.NetworkCallsMade {
		t.Fatalf("production boundary opened: %+v", receipt)
	}
	if receipt.MaterializedDirectoryCount != 3 || receipt.MaterializedFileCount != 2 || receipt.MaterializedBytes != int64(len("mesh-payload")+len("texture-payload")) {
		t.Fatalf("unexpected counts: %+v", receipt)
	}
	meshBytes, err := os.ReadFile(filepath.Join(destinationRoot, "meshes", "actors", "example.nif"))
	if err != nil || string(meshBytes) != "mesh-payload" {
		t.Fatalf("unexpected mesh payload: %q err=%v", string(meshBytes), err)
	}
	textureBytes, err := os.ReadFile(filepath.Join(destinationRoot, "textures", "example.dds"))
	if err != nil || string(textureBytes) != "texture-payload" {
		t.Fatalf("unexpected texture payload: %q err=%v", string(textureBytes), err)
	}
	encoded, err := json.Marshal(receipt)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), stagingRoot) || strings.Contains(string(encoded), destinationRoot) {
		t.Fatalf("receipt leaked absolute path: %s", encoded)
	}
}

func TestExecuteRejectsPreflightBindingDrift(t *testing.T) {
	transcriptBytes, preflightBytes, stagingRoot, destinationRoot := fixture(t)
	var preflight transactionpreflight.Result
	if err := json.Unmarshal(preflightBytes, &preflight); err != nil {
		t.Fatal(err)
	}
	preflight.TransactionReplayPreflightSHA256 = upperSHA256([]byte("drift"))
	mutated, err := json.Marshal(preflight)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Execute(transcriptBytes, mutated, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if !errors.Is(err, ErrPreflightBinding) {
		t.Fatalf("expected ErrPreflightBinding, got %v", err)
	}
	if _, statErr := os.Lstat(destinationRoot); !os.IsNotExist(statErr) {
		t.Fatalf("destination should remain absent, stat err=%v", statErr)
	}
}

func TestExecuteRollsBackOnSourceDriftDuringTransaction(t *testing.T) {
	transcriptBytes, preflightBytes, stagingRoot, destinationRoot := fixture(t)
	_, err := executeWithHooks(transcriptBytes, preflightBytes, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	}, hooks{BeforeFileCopy: func(index int, sourcePath, destinationPath string) error {
		if index == 1 {
			return os.WriteFile(sourcePath, []byte("changed-after-preflight"), 0o600)
		}
		return nil
	}})
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
	if _, statErr := os.Lstat(destinationRoot); !os.IsNotExist(statErr) {
		t.Fatalf("rollback must remove destination root, stat err=%v", statErr)
	}
}

func TestExecuteRejectsExistingDestination(t *testing.T) {
	transcriptBytes, preflightBytes, stagingRoot, destinationRoot := fixture(t)
	if err := os.Mkdir(destinationRoot, 0o700); err != nil {
		t.Fatal(err)
	}
	_, err := Execute(transcriptBytes, preflightBytes, Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if !errors.Is(err, transactionpreflight.ErrDestinationExists) {
		t.Fatalf("expected destination-exists failure, got %v", err)
	}
}

func fixture(t *testing.T) ([]byte, []byte, string, string) {
	t.Helper()
	root := t.TempDir()
	stagingRoot := filepath.Join(root, "staging")
	destinationParent := filepath.Join(root, "destinations")
	if err := os.MkdirAll(stagingRoot, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(destinationParent, 0o700); err != nil {
		t.Fatal(err)
	}
	artifactKey := strings.Repeat("A", 64)
	meshPayload := []byte("mesh-payload")
	texturePayload := []byte("texture-payload")
	meshSource := filepath.Join(stagingRoot, artifactKey, "source", "mesh.bin")
	textureSource := filepath.Join(stagingRoot, artifactKey, "source", "texture.bin")
	if err := os.MkdirAll(filepath.Dir(meshSource), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(meshSource, meshPayload, 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(textureSource, texturePayload, 0o600); err != nil {
		t.Fatal(err)
	}

	transcript := executiontranscript.Transcript{
		SchemaVersion:                     executiontranscript.SchemaVersion,
		Provider:                          "nexusmods",
		GameDomain:                        "skyrimspecialedition",
		MaterializationPlanDocumentSHA256: upperSHA256([]byte("plan-document")),
		ExecutionPreflightDocumentSHA256:  upperSHA256([]byte("execution-preflight-document")),
		SourceMaterializationPlanSHA256:   upperSHA256([]byte("plan-identity")),
		SourceExecutionPreflightSHA256:    upperSHA256([]byte("execution-preflight-identity")),
		DestinationID:                     testDestinationID,
		DirectoryIntents: []executiontranscript.DirectoryIntent{
			{IntentType: executiontranscript.IntentCreateDirectoryExclusive, RelativePath: "meshes", Depth: 1},
			{IntentType: executiontranscript.IntentCreateDirectoryExclusive, RelativePath: "textures", Depth: 1},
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
				RelativePath:        "source/mesh.bin",
				SizeBytes:           int64(len(meshPayload)),
				SHA256:              upperSHA256(meshPayload),
				Category:            "game_asset",
				HandlingClass:       "static_layout",
				TargetRelativePath:  "meshes/actors/example.nif",
				SourceOverlapClass:  staticlayout.OverlapNone,
				ResolutionDecision:  "direct",
			},
			{
				IntentType:          executiontranscript.IntentCreateFileExclusive,
				CandidateID:         "candidate-1",
				GameScopedID:        1,
				FileID:              2,
				ArtifactKey:         artifactKey,
				StagingRelativeRoot: artifactKey,
				RelativePath:        "source/texture.bin",
				SizeBytes:           int64(len(texturePayload)),
				SHA256:              upperSHA256(texturePayload),
				Category:            "game_asset",
				HandlingClass:       "static_layout",
				TargetRelativePath:  "textures/example.dds",
				SourceOverlapClass:  staticlayout.OverlapNone,
				ResolutionDecision:  "direct",
			},
		},
		PlannedDirectoryCount:        3,
		PlannedFileCount:             2,
		PlannedBytes:                 int64(len(meshPayload) + len(texturePayload)),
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
	transcriptBytes, err := json.Marshal(transcript)
	if err != nil {
		t.Fatal(err)
	}
	destinationRoot := filepath.Join(destinationParent, testDestinationID)
	preflight, err := transactionpreflight.Inspect(transcriptBytes, transactionpreflight.Options{
		StagingRoot:       stagingRoot,
		DestinationRoot:   destinationRoot,
		DestinationID:     testDestinationID,
		MaxFileCount:      16,
		MaxDirectoryCount: 16,
		MaxFileBytes:      1 << 20,
		MaxTotalBytes:     1 << 20,
	})
	if err != nil {
		t.Fatal(err)
	}
	preflightBytes, err := json.Marshal(preflight)
	if err != nil {
		t.Fatal(err)
	}
	return transcriptBytes, preflightBytes, stagingRoot, destinationRoot
}

func transactionTranscriptSHA256(source executiontranscript.Transcript) string {
	hash := sha256.New()
	writeTestHashField(hash, source.MaterializationPlanDocumentSHA256)
	writeTestHashField(hash, source.ExecutionPreflightDocumentSHA256)
	writeTestHashField(hash, source.SourceMaterializationPlanSHA256)
	writeTestHashField(hash, source.SourceExecutionPreflightSHA256)
	writeTestHashField(hash, source.DestinationID)
	for _, directory := range source.DirectoryIntents {
		writeTestHashField(hash, directory.IntentType)
		writeTestHashField(hash, strings.ToLower(directory.RelativePath))
		writeTestHashField(hash, strconv.Itoa(directory.Depth))
	}
	for _, file := range source.FileIntents {
		writeTestHashField(hash, file.IntentType)
		writeTestHashField(hash, strings.ToLower(file.TargetRelativePath))
		writeTestHashField(hash, file.CandidateID)
		writeTestHashField(hash, file.ArtifactKey)
		writeTestHashField(hash, file.RelativePath)
		writeTestHashField(hash, strconv.FormatInt(file.SizeBytes, 10))
		writeTestHashField(hash, file.SHA256)
		writeTestHashField(hash, file.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func writeTestHashField(writer io.Writer, value string) {
	_, _ = io.WriteString(writer, strconv.Itoa(len(value)))
	_, _ = io.WriteString(writer, ":")
	_, _ = io.WriteString(writer, value)
	_, _ = io.WriteString(writer, "\n")
}

func upperSHA256(data []byte) string {
	digest := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(digest[:]))
}
