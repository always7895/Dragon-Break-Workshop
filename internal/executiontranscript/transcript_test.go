package executiontranscript

import (
	"encoding/json"
	"errors"
	"testing"

	"skyrimmodops/supervisor/internal/executionpreflight"
	"skyrimmodops/supervisor/internal/materializationplan"
	"skyrimmodops/supervisor/internal/staticlayout"
)

func TestBuildProducesDeterministicExclusiveCreationTranscript(t *testing.T) {
	planBytes, preflightBytes := validDocuments(t)
	got, err := Build(planBytes, preflightBytes, Options{
		MaxOperationCount: 10,
		MaxDirectoryCount: 10,
		MaxFileBytes:      1024,
		MaxTotalBytes:     4096,
	})
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if got.SchemaVersion != SchemaVersion || got.PlannedFileCount != 2 || got.PlannedDirectoryCount != 3 || got.PlannedBytes != 7 {
		t.Fatalf("unexpected transcript summary: %+v", got)
	}
	wantDirectories := []string{"meshes", "textures", "textures/foo"}
	for i, want := range wantDirectories {
		if got.DirectoryIntents[i].RelativePath != want || got.DirectoryIntents[i].IntentType != IntentCreateDirectoryExclusive {
			t.Fatalf("directory intent %d = %+v, want %q", i, got.DirectoryIntents[i], want)
		}
	}
	if got.FileIntents[0].TargetRelativePath != "meshes/a.nif" || got.FileIntents[1].TargetRelativePath != "textures/foo/b.dds" {
		t.Fatalf("unexpected file intent order: %+v", got.FileIntents)
	}
	if !got.ParentBeforeChildDirectories || !got.ExactFileIntentCoverage || !got.ExclusiveCreationRequired || got.OverwriteAuthorized || !got.DestinationRootMustBeNew || !got.RollbackOnFailureRequired {
		t.Fatalf("exclusive creation safety flags weakened: %+v", got)
	}
	if !got.PlanningOnly || got.FilesystemReadsMade || got.FilesystemWritesMade || got.ProviderCallsMade || got.NetworkCallsMade || got.Installation || got.FormalProfileWrite || got.ModActivation || got.LOOTApply || got.LoadOrderApply || got.CloudAutomaticInvocation {
		t.Fatalf("planning-only boundary weakened: %+v", got)
	}
	if !validUpperHex64(got.TransactionTranscriptSHA256) {
		t.Fatalf("invalid transaction transcript sha: %q", got.TransactionTranscriptSHA256)
	}

	again, err := Build(planBytes, preflightBytes, Options{10, 10, 1024, 4096})
	if err != nil {
		t.Fatalf("second Build() error = %v", err)
	}
	if again.TransactionTranscriptSHA256 != got.TransactionTranscriptSHA256 {
		t.Fatalf("transcript hash is not deterministic: %s != %s", again.TransactionTranscriptSHA256, got.TransactionTranscriptSHA256)
	}
}

func TestBuildRejectsTamperedPreflightIdentity(t *testing.T) {
	planBytes, preflightBytes := validDocuments(t)
	var preflight executionpreflight.Result
	if err := json.Unmarshal(preflightBytes, &preflight); err != nil {
		t.Fatal(err)
	}
	preflight.ExecutionPreflightSHA256 = hex64("9")
	preflightBytes = mustJSON(t, preflight)
	_, err := Build(planBytes, preflightBytes, Options{10, 10, 1024, 4096})
	if !errors.Is(err, ErrPreflightIdentity) {
		t.Fatalf("Build() error = %v, want ErrPreflightIdentity", err)
	}
}

func TestBuildRejectsFileDirectoryTopologyCollision(t *testing.T) {
	plan, preflight := validValues(t)
	plan.Operations[0].TargetRelativePath = "meshes"
	plan.Operations[1].TargetRelativePath = "meshes/a.nif"
	plan.MaterializationPlanSHA256 = planSHA256(plan.MaterializationPreflightDocumentSHA256, plan.SourceMaterializationPreflightSHA256, plan.TargetRoot, plan.Operations)
	planBytes := mustJSON(t, plan)
	preflight.MaterializationPlanDocumentSHA256 = sha256Upper(planBytes)
	preflight.SourceMaterializationPlanSHA256 = plan.MaterializationPlanSHA256
	preflight.ExecutionPreflightSHA256 = executionPreflightSHA256(preflight.MaterializationPlanDocumentSHA256, preflight.DestinationAdmissionDocumentSHA256, preflight.DestinationID, plan, preflight.SourceDestinationAdmissionSHA256)
	preflightBytes := mustJSON(t, preflight)
	_, err := Build(planBytes, preflightBytes, Options{10, 10, 1024, 4096})
	if !errors.Is(err, ErrTargetTopology) {
		t.Fatalf("Build() error = %v, want ErrTargetTopology", err)
	}
}

func TestBuildRejectsDirectoryLimit(t *testing.T) {
	planBytes, preflightBytes := validDocuments(t)
	_, err := Build(planBytes, preflightBytes, Options{10, 2, 1024, 4096})
	if !errors.Is(err, ErrTranscriptLimit) {
		t.Fatalf("Build() error = %v, want ErrTranscriptLimit", err)
	}
}

func TestBuildRejectsUnknownJSONFields(t *testing.T) {
	planBytes, preflightBytes := validDocuments(t)
	var raw map[string]any
	if err := json.Unmarshal(preflightBytes, &raw); err != nil {
		t.Fatal(err)
	}
	raw["unexpected"] = true
	preflightBytes = mustJSON(t, raw)
	_, err := Build(planBytes, preflightBytes, Options{10, 10, 1024, 4096})
	if !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("Build() error = %v, want ErrInvalidInput", err)
	}
}

func validDocuments(t *testing.T) ([]byte, []byte) {
	t.Helper()
	plan, preflight := validValues(t)
	planBytes := mustJSON(t, plan)
	preflight.MaterializationPlanDocumentSHA256 = sha256Upper(planBytes)
	preflight.SourceMaterializationPlanSHA256 = plan.MaterializationPlanSHA256
	preflight.ExecutionPreflightSHA256 = executionPreflightSHA256(preflight.MaterializationPlanDocumentSHA256, preflight.DestinationAdmissionDocumentSHA256, preflight.DestinationID, plan, preflight.SourceDestinationAdmissionSHA256)
	return planBytes, mustJSON(t, preflight)
}

func validValues(t *testing.T) (materializationplan.Plan, executionpreflight.Result) {
	t.Helper()
	plan := materializationplan.Plan{
		SchemaVersion:                          materializationplan.SchemaVersion,
		Provider:                               "nexusmods",
		GameDomain:                             "skyrimspecialedition",
		MaterializationPreflightDocumentSHA256: hex64("E"),
		SourceMaterializationPreflightSHA256:   hex64("F"),
		TargetRoot:                             "Data",
		Operations: []materializationplan.Operation{
			{
				OperationType:       materializationplan.OperationCopyNewFile,
				CandidateID:         "candidate-a",
				GameScopedID:        1,
				FileID:              10,
				ArtifactKey:         hex64("A"),
				StagingRelativeRoot: hex64("A"),
				RelativePath:        "payload/a.nif",
				SizeBytes:           3,
				SHA256:              hex64("B"),
				Category:            "game_asset",
				HandlingClass:       "static_layout",
				TargetRelativePath:  "meshes/a.nif",
				SourceOverlapClass:  staticlayout.OverlapNone,
				ResolutionDecision:  "direct",
			},
			{
				OperationType:       materializationplan.OperationCopyNewFile,
				CandidateID:         "candidate-b",
				GameScopedID:        2,
				FileID:              20,
				ArtifactKey:         hex64("C"),
				StagingRelativeRoot: hex64("C"),
				RelativePath:        "payload/b.dds",
				SizeBytes:           4,
				SHA256:              hex64("D"),
				Category:            "game_asset",
				HandlingClass:       "static_layout",
				TargetRelativePath:  "textures/foo/b.dds",
				SourceOverlapClass:  staticlayout.OverlapNone,
				ResolutionDecision:  "direct",
			},
		},
		PlannedOperationCount:      2,
		PlannedBytes:               7,
		SourcePreflightRevalidated: true,
		ExactOperationCoverage:     true,
		AllTargetPathsUnique:       true,
		OverwriteAuthorized:        false,
		DestinationRootMustBeNew:   true,
		PlanningOnly:               true,
		FilesystemReadsMade:        false,
		FilesystemWritesMade:       false,
		ProviderCallsMade:          false,
		NetworkCallsMade:           false,
		Installation:               false,
		FormalProfileWrite:         false,
		ModActivation:              false,
		LOOTApply:                  false,
		LoadOrderApply:             false,
		CloudAutomaticInvocation:   false,
	}
	plan.MaterializationPlanSHA256 = planSHA256(plan.MaterializationPreflightDocumentSHA256, plan.SourceMaterializationPreflightSHA256, plan.TargetRoot, plan.Operations)

	preflight := executionpreflight.Result{
		SchemaVersion:                      executionpreflight.SchemaVersion,
		Provider:                           plan.Provider,
		GameDomain:                         plan.GameDomain,
		DestinationAdmissionDocumentSHA256: hex64("1"),
		SourceDestinationAdmissionSHA256:   hex64("2"),
		DestinationID:                      "modops-materialization-0123456789ABCDEF",
		VerifiedOperationCount:             plan.PlannedOperationCount,
		VerifiedBytes:                      plan.PlannedBytes,
		PlanAndAdmissionRevalidated:        true,
		AllSourceIdentitiesRechecked:       true,
		SourcePathResolutionValidated:      true,
		DestinationReadmitted:              true,
		DestinationRootAbsent:              true,
		PlanningOnly:                       true,
		SourceFilesystemReadsMade:          true,
		DestinationFilesystemReadsMade:     true,
		FilesystemWritesMade:               false,
		ProviderCallsMade:                  false,
		NetworkCallsMade:                   false,
		Installation:                       false,
		FormalProfileWrite:                 false,
		ModActivation:                      false,
		LOOTApply:                          false,
		LoadOrderApply:                     false,
		CloudAutomaticInvocation:           false,
	}
	return plan, preflight
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func hex64(value string) string {
	out := ""
	for len(out) < 64 {
		out += value
	}
	return out[:64]
}
