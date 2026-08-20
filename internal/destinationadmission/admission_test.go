package destinationadmission

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/materializationplan"
	"skyrimmodops/supervisor/internal/staticlayout"
)

const testHex = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"

func TestInspectAdmitsAbsentChildWithoutSerializingPath(t *testing.T) {
	parent := t.TempDir()
	root := filepath.Join(parent, "fresh-destination")
	plan := validPlan()
	data := mustPlanJSON(t, plan)

	result, err := Inspect(data, Options{
		DestinationRoot:   root,
		MaxOperationCount: 10,
		MaxFileBytes:      1024,
		MaxTotalBytes:     4096,
	})
	if err != nil {
		t.Fatalf("Inspect() error = %v", err)
	}
	if !result.DestinationRootAbsent || !result.DestinationParentExists || !result.DestinationParentDirectory ||
		!result.DestinationParentUnredirected || !result.PlanRevalidated {
		t.Fatalf("unexpected admission result: %+v", result)
	}
	if result.SourceFilesystemAccessed || !result.DestinationFilesystemReadsMade || result.FilesystemWritesMade ||
		result.ProviderCallsMade || result.NetworkCallsMade || result.Installation || result.FormalProfileWrite ||
		result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatalf("safety boundary opened: %+v", result)
	}
	encoded, err := json.Marshal(result)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), root) || strings.Contains(string(encoded), parent) {
		t.Fatalf("absolute destination path leaked into serialized result: %s", encoded)
	}
}

func TestInspectRejectsUnsafeDestinationRootName(t *testing.T) {
	for _, name := range []string{"CON", "fresh.", "bad:name"} {
		t.Run(name, func(t *testing.T) {
			_, err := Inspect(mustPlanJSON(t, validPlan()), Options{
				DestinationRoot:   filepath.Join(t.TempDir(), name),
				MaxOperationCount: 10,
				MaxFileBytes:      1024,
				MaxTotalBytes:     4096,
			})
			if !errors.Is(err, ErrDestinationUnsafe) {
				t.Fatalf("error = %v, want ErrDestinationUnsafe", err)
			}
		})
	}
}

func TestInspectRejectsExistingDestination(t *testing.T) {
	root := filepath.Join(t.TempDir(), "existing")
	if err := os.Mkdir(root, 0o700); err != nil {
		t.Fatal(err)
	}
	_, err := Inspect(mustPlanJSON(t, validPlan()), Options{
		DestinationRoot:   root,
		MaxOperationCount: 10,
		MaxFileBytes:      1024,
		MaxTotalBytes:     4096,
	})
	if !errors.Is(err, ErrDestinationExists) {
		t.Fatalf("error = %v, want ErrDestinationExists", err)
	}
}

func TestInspectRejectsRedirectedDestinationParent(t *testing.T) {
	base := t.TempDir()
	realParent := filepath.Join(base, "real")
	if err := os.Mkdir(realParent, 0o700); err != nil {
		t.Fatal(err)
	}
	redirect := filepath.Join(base, "redirect")
	if err := os.Symlink(realParent, redirect); err != nil {
		if runtime.GOOS == "windows" {
			t.Skipf("symlink creation unavailable on Windows runner: %v", err)
		}
		t.Fatal(err)
	}
	_, err := Inspect(mustPlanJSON(t, validPlan()), Options{
		DestinationRoot:   filepath.Join(redirect, "fresh"),
		MaxOperationCount: 10,
		MaxFileBytes:      1024,
		MaxTotalBytes:     4096,
	})
	if !errors.Is(err, ErrDestinationUnsafe) {
		t.Fatalf("error = %v, want ErrDestinationUnsafe", err)
	}
}

func TestInspectRejectsPlanHashDrift(t *testing.T) {
	plan := validPlan()
	plan.Operations[0].TargetRelativePath = "meshes/changed.nif"
	_, err := Inspect(mustPlanJSON(t, plan), Options{
		DestinationRoot:   filepath.Join(t.TempDir(), "fresh"),
		MaxOperationCount: 10,
		MaxFileBytes:      1024,
		MaxTotalBytes:     4096,
	})
	if !errors.Is(err, ErrUnsafePlan) {
		t.Fatalf("error = %v, want ErrUnsafePlan", err)
	}
}

func TestInspectRejectsTargetFileDirectoryAncestorConflict(t *testing.T) {
	plan := validPlan()
	plan.Operations = []materializationplan.Operation{
		{
			OperationType:       materializationplan.OperationCopyNewFile,
			CandidateID:         "candidate-1",
			GameScopedID:        1,
			FileID:              2,
			ArtifactKey:         testHex,
			StagingRelativeRoot: testHex,
			RelativePath:        "root-file.bin",
			SizeBytes:           4,
			SHA256:              testHex,
			Category:            "game_asset",
			HandlingClass:       "static_layout",
			TargetRelativePath:  "meshes",
			SourceOverlapClass:  staticlayout.OverlapNone,
			ResolutionDecision:  "direct",
		},
		{
			OperationType:       materializationplan.OperationCopyNewFile,
			CandidateID:         "candidate-1",
			GameScopedID:        1,
			FileID:              2,
			ArtifactKey:         testHex,
			StagingRelativeRoot: testHex,
			RelativePath:        "nested-file.bin",
			SizeBytes:           4,
			SHA256:              testHex,
			Category:            "game_asset",
			HandlingClass:       "static_layout",
			TargetRelativePath:  "meshes/example.nif",
			SourceOverlapClass:  staticlayout.OverlapNone,
			ResolutionDecision:  "direct",
		},
	}
	plan.PlannedOperationCount = len(plan.Operations)
	plan.PlannedBytes = 8
	plan.MaterializationPlanSHA256 = independentPlanSHA256(plan)

	_, err := Inspect(mustPlanJSON(t, plan), Options{
		DestinationRoot:   filepath.Join(t.TempDir(), "fresh"),
		MaxOperationCount: 10,
		MaxFileBytes:      1024,
		MaxTotalBytes:     4096,
	})
	if !errors.Is(err, ErrUnsafePlan) {
		t.Fatalf("error = %v, want ErrUnsafePlan", err)
	}
}

func TestInspectRejectsOperationAndByteLimits(t *testing.T) {
	data := mustPlanJSON(t, validPlan())
	root := filepath.Join(t.TempDir(), "fresh")
	if _, err := Inspect(data, Options{
		DestinationRoot:   root,
		MaxOperationCount: 1,
		MaxFileBytes:      2,
		MaxTotalBytes:     4096,
	}); !errors.Is(err, ErrAdmissionLimit) {
		t.Fatalf("per-file limit error = %v, want ErrAdmissionLimit", err)
	}
	if _, err := Inspect(data, Options{
		DestinationRoot:   root,
		MaxOperationCount: 1,
		MaxFileBytes:      4096,
		MaxTotalBytes:     2,
	}); !errors.Is(err, ErrAdmissionLimit) {
		t.Fatalf("total limit error = %v, want ErrAdmissionLimit", err)
	}
}

func TestInspectRejectsAggregateByteOverflow(t *testing.T) {
	const largeSize int64 = 4000000000000000000
	plan := validPlan()
	operations := make([]materializationplan.Operation, 0, 5)
	for i := 0; i < 5; i++ {
		suffix := strconv.Itoa(i)
		operations = append(operations, materializationplan.Operation{
			OperationType:       materializationplan.OperationCopyNewFile,
			CandidateID:         "candidate-1",
			GameScopedID:        1,
			FileID:              int64(i + 1),
			ArtifactKey:         testHex,
			StagingRelativeRoot: testHex,
			RelativePath:        "overflow-" + suffix + ".bin",
			SizeBytes:           largeSize,
			SHA256:              testHex,
			Category:            "game_asset",
			HandlingClass:       "static_layout",
			TargetRelativePath:  "meshes/overflow-" + suffix + ".bin",
			SourceOverlapClass:  staticlayout.OverlapNone,
			ResolutionDecision:  "direct",
		})
	}
	plan.Operations = operations
	plan.PlannedOperationCount = len(operations)
	plan.PlannedBytes = 1553255926290448384
	plan.MaterializationPlanSHA256 = independentPlanSHA256(plan)

	_, err := Inspect(mustPlanJSON(t, plan), Options{
		DestinationRoot:   filepath.Join(t.TempDir(), "fresh"),
		MaxOperationCount: 10,
		MaxFileBytes:      9223372036854775807,
		MaxTotalBytes:     9223372036854775807,
	})
	if !errors.Is(err, ErrAdmissionLimit) {
		t.Fatalf("error = %v, want ErrAdmissionLimit", err)
	}
}

func validPlan() materializationplan.Plan {
	operations := []materializationplan.Operation{{
		OperationType:       materializationplan.OperationCopyNewFile,
		CandidateID:         "candidate-1",
		GameScopedID:        1,
		FileID:              2,
		ArtifactKey:         testHex,
		StagingRelativeRoot: testHex,
		RelativePath:        "meshes/example.nif",
		SizeBytes:           4,
		SHA256:              testHex,
		Category:            "game_asset",
		HandlingClass:       "static_layout",
		TargetRelativePath:  "meshes/example.nif",
		SourceOverlapClass:  staticlayout.OverlapNone,
		ResolutionDecision:  "direct",
	}}
	plan := materializationplan.Plan{
		SchemaVersion:                          materializationplan.SchemaVersion,
		Provider:                               "nexusmods",
		GameDomain:                             "skyrimspecialedition",
		MaterializationPreflightDocumentSHA256: testHex,
		SourceMaterializationPreflightSHA256:   testHex,
		TargetRoot:                             "Data",
		Operations:                             operations,
		PlannedOperationCount:                  len(operations),
		PlannedBytes:                           4,
		SourcePreflightRevalidated:             true,
		ExactOperationCoverage:                 true,
		AllTargetPathsUnique:                   true,
		OverwriteAuthorized:                    false,
		DestinationRootMustBeNew:               true,
		PlanningOnly:                           true,
		FilesystemReadsMade:                    false,
		FilesystemWritesMade:                   false,
		ProviderCallsMade:                      false,
		NetworkCallsMade:                       false,
		Installation:                           false,
		FormalProfileWrite:                     false,
		ModActivation:                          false,
		LOOTApply:                              false,
		LoadOrderApply:                         false,
		CloudAutomaticInvocation:               false,
	}
	plan.MaterializationPlanSHA256 = independentPlanSHA256(plan)
	return plan
}

func independentPlanSHA256(plan materializationplan.Plan) string {
	hash := sha256.New()
	writeTestField(hash, plan.MaterializationPreflightDocumentSHA256)
	writeTestField(hash, plan.SourceMaterializationPreflightSHA256)
	writeTestField(hash, plan.TargetRoot)
	for _, operation := range plan.Operations {
		writeTestField(hash, operation.OperationType)
		writeTestField(hash, strings.ToLower(operation.TargetRelativePath))
		writeTestField(hash, operation.CandidateID)
		writeTestField(hash, operation.ArtifactKey)
		writeTestField(hash, operation.RelativePath)
		writeTestField(hash, strconv.FormatInt(operation.SizeBytes, 10))
		writeTestField(hash, operation.SHA256)
		writeTestField(hash, operation.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func writeTestField(w io.Writer, value string) {
	_, _ = w.Write([]byte(value))
	_, _ = w.Write([]byte{0})
}

func mustPlanJSON(t *testing.T, plan materializationplan.Plan) []byte {
	t.Helper()
	data, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	return data
}
