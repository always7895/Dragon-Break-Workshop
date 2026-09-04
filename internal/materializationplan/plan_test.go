package materializationplan

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/layoutpreflight"
	"skyrimmodops/supervisor/internal/staticlayout"
)

func TestBuildValidImmutablePlan(t *testing.T) {
	source := validPreflight()
	data := mustJSON(t, source)
	plan, err := Build(data, Options{MaxOperationCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if plan.SchemaVersion != SchemaVersion || plan.TargetRoot != "Data" {
		t.Fatalf("unexpected plan identity: %#v", plan)
	}
	if plan.PlannedOperationCount != 2 || plan.PlannedBytes != 30 || len(plan.Operations) != 2 {
		t.Fatalf("unexpected plan counts: %#v", plan)
	}
	if plan.MaterializationPreflightDocumentSHA256 == "" || !validUpperHex64(plan.MaterializationPlanSHA256) {
		t.Fatalf("missing deterministic hashes: %#v", plan)
	}
	if !plan.SourcePreflightRevalidated || !plan.ExactOperationCoverage || !plan.AllTargetPathsUnique || plan.OverwriteAuthorized || !plan.DestinationRootMustBeNew || !plan.PlanningOnly {
		t.Fatalf("safety gates weakened: %#v", plan)
	}
	if plan.FilesystemReadsMade || plan.FilesystemWritesMade || plan.ProviderCallsMade || plan.NetworkCallsMade || plan.Installation || plan.FormalProfileWrite || plan.ModActivation || plan.LOOTApply || plan.LoadOrderApply || plan.CloudAutomaticInvocation {
		t.Fatalf("execution boundary opened: %#v", plan)
	}
	for _, operation := range plan.Operations {
		if operation.OperationType != OperationCopyNewFile {
			t.Fatalf("unexpected operation type %q", operation.OperationType)
		}
	}
	plan2, err := Build(data, Options{MaxOperationCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if err != nil || plan2.MaterializationPlanSHA256 != plan.MaterializationPlanSHA256 {
		t.Fatalf("plan not deterministic: %v %#v", err, plan2)
	}
}

func TestBuildRejectsPreflightIdentityDrift(t *testing.T) {
	source := validPreflight()
	source.MaterializationPreflightSHA256 = strings.Repeat("F", 64)
	_, err := Build(mustJSON(t, source), Options{MaxOperationCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrUnsafePreflight) {
		t.Fatalf("expected ErrUnsafePreflight, got %v", err)
	}
}

func TestBuildRejectsCaseInsensitiveDuplicateTarget(t *testing.T) {
	source := validPreflight()
	source.Placements[1].TargetRelativePath = "MESHES/A.NIF"
	source.MaterializationPreflightSHA256 = preflightSHA256(source.StaticLayoutResolutionDocumentSHA256, source.SourceStaticLayoutResolutionSHA256, source.Placements)
	_, err := Build(mustJSON(t, source), Options{MaxOperationCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrUnsafePreflight) {
		t.Fatalf("expected ErrUnsafePreflight, got %v", err)
	}
}

func TestBuildRejectsResolutionClassMismatch(t *testing.T) {
	source := validPreflight()
	source.Placements[0].SourceOverlapClass = staticlayout.OverlapConflict
	source.MaterializationPreflightSHA256 = preflightSHA256(source.StaticLayoutResolutionDocumentSHA256, source.SourceStaticLayoutResolutionSHA256, source.Placements)
	_, err := Build(mustJSON(t, source), Options{MaxOperationCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrUnsafePreflight) {
		t.Fatalf("expected ErrUnsafePreflight, got %v", err)
	}
}

func TestBuildFailsClosedOnPlanningLimits(t *testing.T) {
	source := validPreflight()
	data := mustJSON(t, source)
	cases := []Options{
		{MaxOperationCount: 1, MaxFileBytes: 1024, MaxTotalBytes: 4096},
		{MaxOperationCount: 10, MaxFileBytes: 19, MaxTotalBytes: 4096},
		{MaxOperationCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 29},
	}
	for _, options := range cases {
		_, err := Build(data, options)
		if !errors.Is(err, ErrPlanningLimit) {
			t.Fatalf("options %#v: expected ErrPlanningLimit, got %v", options, err)
		}
	}
}

func TestBuildRejectsDuplicateAndCaseFoldedDuplicateKeys(t *testing.T) {
	data := string(mustJSON(t, validPreflight()))
	for _, duplicate := range []string{
		strings.Replace(data, `"schema_version":`, `"schema_version":"tampered","schema_version":`, 1),
		strings.Replace(data, `"schema_version":`, `"Schema_Version":"tampered","schema_version":`, 1),
	} {
		_, err := Build([]byte(duplicate), Options{MaxOperationCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
		if !errors.Is(err, ErrInvalidPreflight) {
			t.Fatalf("expected duplicate key to fail with ErrInvalidPreflight, got %v", err)
		}
	}
}

func TestBuildRejectsUnknownInputField(t *testing.T) {
	source := validPreflight()
	var document map[string]any
	if err := json.Unmarshal(mustJSON(t, source), &document); err != nil {
		t.Fatal(err)
	}
	document["unexpected"] = true
	data := mustJSON(t, document)
	_, err := Build(data, Options{MaxOperationCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrInvalidPreflight) {
		t.Fatalf("expected ErrInvalidPreflight, got %v", err)
	}
}

func validPreflight() layoutpreflight.Result {
	placements := []layoutpreflight.PlacementSeal{
		{
			CandidateID:         "candidate-a",
			GameScopedID:        100,
			FileID:              1001,
			ArtifactKey:         strings.Repeat("A", 64),
			StagingRelativeRoot: strings.Repeat("A", 64),
			RelativePath:        "meshes/a.nif",
			SizeBytes:           10,
			SHA256:              strings.Repeat("C", 64),
			Category:            "game_asset",
			HandlingClass:       "static_layout",
			TargetRelativePath:  "meshes/a.nif",
			SourceOverlapClass:  staticlayout.OverlapNone,
			ResolutionDecision:  "direct",
		},
		{
			CandidateID:         "candidate-b",
			GameScopedID:        200,
			FileID:              2002,
			ArtifactKey:         strings.Repeat("B", 64),
			StagingRelativeRoot: strings.Repeat("B", 64),
			RelativePath:        "textures/b.dds",
			SizeBytes:           20,
			SHA256:              strings.Repeat("D", 64),
			Category:            "game_asset",
			HandlingClass:       "static_layout",
			TargetRelativePath:  "textures/b.dds",
			SourceOverlapClass:  staticlayout.OverlapNone,
			ResolutionDecision:  "direct",
		},
	}
	source := layoutpreflight.Result{
		SchemaVersion:                        layoutpreflight.SchemaVersion,
		Provider:                             "nexusmods",
		GameDomain:                           "skyrimspecialedition",
		StaticLayoutResolutionDocumentSHA256: strings.Repeat("E", 64),
		SourceStaticLayoutResolutionSHA256:   strings.Repeat("F", 64),
		TargetRoot:                           "Data",
		Placements:                           placements,
		VerifiedPlacementCount:               len(placements),
		VerifiedBytes:                        30,
		AllSourceIdentitiesRechecked:         true,
		AllTargetPathsUnique:                 true,
		SourcePathResolutionValidated:        true,
		SymlinksAndSpecialFilesRejected:      true,
		PlanningOnly:                         true,
		FilesystemReadsMade:                  true,
		FilesystemWritesMade:                 false,
		ProviderCallsMade:                    false,
		NetworkCallsMade:                     false,
		Installation:                         false,
		FormalProfileWrite:                   false,
		ModActivation:                        false,
		LOOTApply:                            false,
		LoadOrderApply:                       false,
		CloudAutomaticInvocation:             false,
	}
	source.MaterializationPreflightSHA256 = preflightSHA256(source.StaticLayoutResolutionDocumentSHA256, source.SourceStaticLayoutResolutionSHA256, source.Placements)
	return source
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}
