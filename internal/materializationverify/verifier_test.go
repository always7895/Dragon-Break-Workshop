package materializationverify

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
	"skyrimmodops/supervisor/internal/materializeexec"
	"skyrimmodops/supervisor/internal/transactionpreflight"
)

type fixture struct {
	transcriptBytes []byte
	preflightBytes  []byte
	receiptBytes    []byte
	destinationRoot string
	destinationID   string
	filePath        string
	options         Options
}

func TestVerifyMaterializedDestination(t *testing.T) {
	fx := makeFixture(t)
	seal, err := Verify(fx.transcriptBytes, fx.preflightBytes, fx.receiptBytes, fx.options)
	if err != nil {
		t.Fatalf("Verify() error = %v", err)
	}
	if !seal.ReadOnlyVerification || seal.FilesystemWritesMade || seal.Installation || !seal.ExactDestinationCoverageVerified || !seal.DestinationIdentitiesRechecked {
		t.Fatalf("unexpected safety flags: %+v", seal)
	}
	if seal.VerifiedDirectoryCount != 1 || seal.VerifiedFileCount != 1 || seal.VerifiedBytes != 3 {
		t.Fatalf("unexpected counts: %+v", seal)
	}
	if !validUpperHex64(seal.MaterializedDestinationSealSHA256) {
		t.Fatalf("invalid seal identity: %q", seal.MaterializedDestinationSealSHA256)
	}
}

func TestVerifyRejectsUnexpectedDestinationFile(t *testing.T) {
	fx := makeFixture(t)
	if err := os.WriteFile(filepath.Join(fx.destinationRoot, "unexpected.txt"), []byte("x"), 0o644); err != nil {
		t.Fatal(err)
	}
	_, err := Verify(fx.transcriptBytes, fx.preflightBytes, fx.receiptBytes, fx.options)
	if !errors.Is(err, ErrUnexpectedDestinationEntry) {
		t.Fatalf("expected ErrUnexpectedDestinationEntry, got %v", err)
	}
}

func TestVerifyRejectsSameSizeDestinationMutation(t *testing.T) {
	fx := makeFixture(t)
	if err := os.WriteFile(fx.filePath, []byte("xyz"), 0o644); err != nil {
		t.Fatal(err)
	}
	_, err := Verify(fx.transcriptBytes, fx.preflightBytes, fx.receiptBytes, fx.options)
	if !errors.Is(err, ErrDestinationIdentity) {
		t.Fatalf("expected ErrDestinationIdentity, got %v", err)
	}
}

func TestVerifyRejectsReceiptBindingDrift(t *testing.T) {
	fx := makeFixture(t)
	var receipt materializeexec.Receipt
	if err := json.Unmarshal(fx.receiptBytes, &receipt); err != nil {
		t.Fatal(err)
	}
	receipt.MaterializedBytes++
	mutated, err := json.Marshal(receipt)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Verify(fx.transcriptBytes, fx.preflightBytes, mutated, fx.options)
	if !errors.Is(err, ErrReceiptBinding) {
		t.Fatalf("expected ErrReceiptBinding, got %v", err)
	}
}

func TestVerifyRejectsVerificationLimit(t *testing.T) {
	fx := makeFixture(t)
	fx.options.MaxFileBytes = 2
	_, err := Verify(fx.transcriptBytes, fx.preflightBytes, fx.receiptBytes, fx.options)
	if !errors.Is(err, ErrVerificationLimit) {
		t.Fatalf("expected ErrVerificationLimit, got %v", err)
	}
}

func makeFixture(t *testing.T) fixture {
	t.Helper()
	parent := t.TempDir()
	destinationID := "modops-materialization-0123456789ABCDEF"
	destinationRoot := filepath.Join(parent, destinationID)
	if err := os.Mkdir(destinationRoot, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(destinationRoot, "meshes"), 0o755); err != nil {
		t.Fatal(err)
	}
	filePath := filepath.Join(destinationRoot, "meshes", "example.nif")
	content := []byte("abc")
	if err := os.WriteFile(filePath, content, 0o644); err != nil {
		t.Fatal(err)
	}
	digest := sha256.Sum256(content)
	fileSHA := strings.ToUpper(hex.EncodeToString(digest[:]))

	artifactKey := strings.Repeat("A", 64)
	transcript := executiontranscript.Transcript{
		SchemaVersion:                     executiontranscript.SchemaVersion,
		Provider:                          "nexusmods",
		GameDomain:                        "skyrimspecialedition",
		MaterializationPlanDocumentSHA256: strings.Repeat("B", 64),
		ExecutionPreflightDocumentSHA256:  strings.Repeat("C", 64),
		SourceMaterializationPlanSHA256:   strings.Repeat("D", 64),
		SourceExecutionPreflightSHA256:    strings.Repeat("E", 64),
		DestinationID:                     destinationID,
		DirectoryIntents: []executiontranscript.DirectoryIntent{{
			IntentType:   executiontranscript.IntentCreateDirectoryExclusive,
			RelativePath: "meshes",
			Depth:        1,
		}},
		FileIntents: []executiontranscript.FileIntent{{
			IntentType:          executiontranscript.IntentCreateFileExclusive,
			CandidateID:         "candidate-1",
			GameScopedID:        1,
			FileID:              2,
			ArtifactKey:         artifactKey,
			StagingRelativeRoot: artifactKey,
			RelativePath:        "meshes/example.nif",
			SizeBytes:           int64(len(content)),
			SHA256:              fileSHA,
			Category:            "game_asset",
			HandlingClass:       "static_layout",
			TargetRelativePath:  "meshes/example.nif",
			SourceOverlapClass:  "none",
			ResolutionDecision:  "direct",
		}},
		PlannedDirectoryCount:        1,
		PlannedFileCount:             1,
		PlannedBytes:                 int64(len(content)),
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
	transcriptDocumentSHA := sha256Upper(transcriptBytes)

	preflight := transactionpreflight.Result{
		SchemaVersion:                     transactionpreflight.SchemaVersion,
		Provider:                          transcript.Provider,
		GameDomain:                        transcript.GameDomain,
		ExecutionTranscriptDocumentSHA256: transcriptDocumentSHA,
		SourceTransactionTranscriptSHA256: transcript.TransactionTranscriptSHA256,
		DestinationID:                     destinationID,
		VerifiedDirectoryCount:            1,
		VerifiedFileCount:                 1,
		VerifiedBytes:                     int64(len(content)),
		TranscriptRevalidated:             true,
		ExclusiveCreationRevalidated:      true,
		SourceIdentitiesRechecked:         true,
		SourcePathResolutionValidated:     true,
		DestinationReadmitted:             true,
		DestinationRootAbsent:             true,
		RollbackOnFailureRequired:         true,
		ReadOnlyPreflight:                 true,
		SourceFilesystemReadsMade:         true,
		DestinationFilesystemReadsMade:    true,
		FilesystemWritesMade:              false,
		DestinationCreation:               false,
		Materialization:                   false,
		ProviderCallsMade:                 false,
		NetworkCallsMade:                  false,
		Installation:                      false,
		FormalProfileWrite:                false,
		ModActivation:                     false,
		LOOTApply:                         false,
		LoadOrderApply:                    false,
		CloudAutomaticInvocation:          false,
	}
	preflight.TransactionReplayPreflightSHA256 = replayPreflightSHA256(transcriptDocumentSHA, transcript, 1, int64(len(content)))
	preflightBytes, err := json.Marshal(preflight)
	if err != nil {
		t.Fatal(err)
	}
	preflightDocumentSHA := sha256Upper(preflightBytes)
	treeSHA := destinationTreeSHA256(transcript.FileIntents)

	receipt := materializeexec.Receipt{
		SchemaVersion:                     materializeexec.SchemaVersion,
		Provider:                          transcript.Provider,
		GameDomain:                        transcript.GameDomain,
		ExecutionTranscriptDocumentSHA256: transcriptDocumentSHA,
		ReplayPreflightDocumentSHA256:     preflightDocumentSHA,
		SourceTransactionTranscriptSHA256: transcript.TransactionTranscriptSHA256,
		SourceReplayPreflightSHA256:       preflight.TransactionReplayPreflightSHA256,
		DestinationID:                     destinationID,
		MaterializedDirectoryCount:        1,
		MaterializedFileCount:             1,
		MaterializedBytes:                 int64(len(content)),
		DestinationTreeSHA256:             treeSHA,
		ReplayPreflightRevalidated:        true,
		ExclusiveCreationEnforced:         true,
		OverwriteAuthorized:               false,
		RollbackOnFailureEnforced:         true,
		SourceIdentitiesRechecked:         true,
		DestinationIdentitiesRechecked:    true,
		DestinationCreated:                true,
		MaterializationPerformed:          true,
		FilesystemReadsMade:               true,
		FilesystemWritesMade:              true,
		ProviderCallsMade:                 false,
		NetworkCallsMade:                  false,
		Installation:                      false,
		FormalProfileWrite:                false,
		ModActivation:                     false,
		LOOTApply:                         false,
		LoadOrderApply:                    false,
		CloudAutomaticInvocation:          false,
		ProductionScopeIncluded:           false,
		DevelopmentOnly:                   true,
	}
	receipt.MaterializationReceiptSHA256 = materializationReceiptSHA256(receipt.ExecutionTranscriptDocumentSHA256, receipt.ReplayPreflightDocumentSHA256, receipt.SourceReplayPreflightSHA256, receipt.DestinationID, receipt.MaterializedDirectoryCount, receipt.MaterializedFileCount, receipt.MaterializedBytes, receipt.DestinationTreeSHA256)
	receiptBytes, err := json.Marshal(receipt)
	if err != nil {
		t.Fatal(err)
	}

	return fixture{
		transcriptBytes: transcriptBytes,
		preflightBytes:  preflightBytes,
		receiptBytes:    receiptBytes,
		destinationRoot: destinationRoot,
		destinationID:   destinationID,
		filePath:        filePath,
		options: Options{
			DestinationRoot:   destinationRoot,
			DestinationID:     destinationID,
			MaxFileCount:      10,
			MaxDirectoryCount: 10,
			MaxFileBytes:      1024,
			MaxTotalBytes:     4096,
		},
	}
}
