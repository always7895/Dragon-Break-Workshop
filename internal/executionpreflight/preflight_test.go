package executionpreflight

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/destinationadmission"
	"skyrimmodops/supervisor/internal/materializationplan"
	"skyrimmodops/supervisor/internal/staticlayout"
)

const testDestinationID = "modops-materialization-0123456789ABCDEF"

func TestInspectPassesWithoutWrites(t *testing.T) {
	fixture := newFixture(t)
	result, err := Inspect(fixture.planBytes, fixture.admissionBytes, fixture.options)
	if err != nil {
		t.Fatalf("Inspect() error = %v", err)
	}
	if result.SchemaVersion != SchemaVersion || result.DestinationID != testDestinationID {
		t.Fatalf("unexpected result identity: %#v", result)
	}
	if !result.PlanAndAdmissionRevalidated || !result.AllSourceIdentitiesRechecked || !result.SourcePathResolutionValidated || !result.DestinationReadmitted || !result.DestinationRootAbsent {
		t.Fatalf("expected closed preflight gates: %#v", result)
	}
	if result.VerifiedOperationCount != 1 || result.VerifiedBytes != int64(len(fixture.content)) {
		t.Fatalf("unexpected verified totals: %#v", result)
	}
	if !result.PlanningOnly || !result.SourceFilesystemReadsMade || !result.DestinationFilesystemReadsMade || result.FilesystemWritesMade || result.ProviderCallsMade || result.NetworkCallsMade || result.Installation || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatalf("safety boundary opened: %#v", result)
	}
	if _, err := os.Lstat(fixture.destinationRoot); !os.IsNotExist(err) {
		t.Fatalf("destination root was created or changed: %v", err)
	}
	encoded, err := json.Marshal(result)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), fixture.stagingRoot) || strings.Contains(string(encoded), fixture.destinationParent) {
		t.Fatal("absolute local path leaked into result")
	}
}

func TestInspectRejectsSourceIdentityDrift(t *testing.T) {
	fixture := newFixture(t)
	if err := os.WriteFile(fixture.sourceFile, []byte("different payload"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Inspect(fixture.planBytes, fixture.admissionBytes, fixture.options); err == nil {
		t.Fatal("expected source identity drift failure")
	}
}

func TestInspectRejectsAdmissionTamper(t *testing.T) {
	fixture := newFixture(t)
	var admission destinationadmission.Result
	if err := json.Unmarshal(fixture.admissionBytes, &admission); err != nil {
		t.Fatal(err)
	}
	admission.DestinationRootAbsent = false
	tampered, err := json.Marshal(admission)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := Inspect(fixture.planBytes, tampered, fixture.options); err == nil {
		t.Fatal("expected admission mismatch failure")
	}
}

func TestInspectRejectsDestinationIdentityMismatch(t *testing.T) {
	fixture := newFixture(t)
	fixture.options.DestinationID = "modops-materialization-FEDCBA9876543210"
	if _, err := Inspect(fixture.planBytes, fixture.admissionBytes, fixture.options); err == nil {
		t.Fatal("expected destination identity mismatch failure")
	}
}

func TestInspectRejectsDestinationIdentityShape(t *testing.T) {
	fixture := newFixture(t)
	fixture.options.DestinationID = "profile-name"
	if _, err := Inspect(fixture.planBytes, fixture.admissionBytes, fixture.options); err == nil {
		t.Fatal("expected opaque destination identity requirement")
	}
}

func TestInspectRejectsDuplicateAndCaseFoldedDuplicateKeys(t *testing.T) {
	fixture := newFixture(t)
	plan := string(fixture.planBytes)
	for _, duplicate := range []string{
		strings.Replace(plan, `"schema_version":`, `"schema_version":"tampered","schema_version":`, 1),
		strings.Replace(plan, `"schema_version":`, `"Schema_Version":"tampered","schema_version":`, 1),
	} {
		if _, err := Inspect([]byte(duplicate), fixture.admissionBytes, fixture.options); err == nil {
			t.Fatal("expected duplicate plan key to fail closed")
		}
	}
}

type fixture struct {
	stagingRoot       string
	destinationParent string
	destinationRoot   string
	sourceFile        string
	content           []byte
	planBytes         []byte
	admissionBytes    []byte
	options           Options
}

func newFixture(t *testing.T) fixture {
	t.Helper()
	stagingRoot := t.TempDir()
	artifactKey := strings.Repeat("A", 64)
	relativePath := "meshes/example.nif"
	content := []byte("synthetic staged payload")
	sourceFile := filepath.Join(stagingRoot, artifactKey, filepath.FromSlash(relativePath))
	if err := os.MkdirAll(filepath.Dir(sourceFile), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(sourceFile, content, 0o600); err != nil {
		t.Fatal(err)
	}

	contentDigest := sha256.Sum256(content)
	operation := materializationplan.Operation{
		OperationType:       materializationplan.OperationCopyNewFile,
		CandidateID:         "candidate-1",
		GameScopedID:        1704,
		FileID:              42,
		ArtifactKey:         artifactKey,
		StagingRelativeRoot: artifactKey,
		RelativePath:        relativePath,
		SizeBytes:           int64(len(content)),
		SHA256:              strings.ToUpper(hex.EncodeToString(contentDigest[:])),
		Category:            "game_asset",
		HandlingClass:       "static_layout",
		TargetRelativePath:  "meshes/example.nif",
		SourceOverlapClass:  staticlayout.OverlapNone,
		ResolutionDecision:  "direct",
	}
	plan := materializationplan.Plan{
		SchemaVersion:                          materializationplan.SchemaVersion,
		Provider:                               "nexusmods",
		GameDomain:                             "skyrimspecialedition",
		MaterializationPreflightDocumentSHA256: strings.Repeat("B", 64),
		SourceMaterializationPreflightSHA256:   strings.Repeat("C", 64),
		TargetRoot:                             "Data",
		Operations:                             []materializationplan.Operation{operation},
		PlannedOperationCount:                  1,
		PlannedBytes:                           int64(len(content)),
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
	plan.MaterializationPlanSHA256 = testPlanSHA256(plan)
	planBytes, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}

	destinationParent := t.TempDir()
	destinationRoot := filepath.Join(destinationParent, testDestinationID)
	limits := destinationadmission.Options{MaxOperationCount: 10, MaxFileBytes: 1 << 20, MaxTotalBytes: 1 << 22, DestinationRoot: destinationRoot}
	admission, err := destinationadmission.Inspect(planBytes, limits)
	if err != nil {
		t.Fatalf("destination admission fixture failed: %v", err)
	}
	admissionBytes, err := json.Marshal(admission)
	if err != nil {
		t.Fatal(err)
	}
	return fixture{
		stagingRoot:       stagingRoot,
		destinationParent: destinationParent,
		destinationRoot:   destinationRoot,
		sourceFile:        sourceFile,
		content:           content,
		planBytes:         planBytes,
		admissionBytes:    admissionBytes,
		options: Options{
			StagingRoot:       stagingRoot,
			DestinationRoot:   destinationRoot,
			DestinationID:     testDestinationID,
			MaxOperationCount: 10,
			MaxFileBytes:      1 << 20,
			MaxTotalBytes:     1 << 22,
		},
	}
}

func testPlanSHA256(plan materializationplan.Plan) string {
	hash := sha256.New()
	testWriteHashField(hash, plan.MaterializationPreflightDocumentSHA256)
	testWriteHashField(hash, plan.SourceMaterializationPreflightSHA256)
	testWriteHashField(hash, plan.TargetRoot)
	for _, operation := range plan.Operations {
		testWriteHashField(hash, operation.OperationType)
		testWriteHashField(hash, strings.ToLower(operation.TargetRelativePath))
		testWriteHashField(hash, operation.CandidateID)
		testWriteHashField(hash, operation.ArtifactKey)
		testWriteHashField(hash, operation.RelativePath)
		testWriteHashField(hash, strconv.FormatInt(operation.SizeBytes, 10))
		testWriteHashField(hash, operation.SHA256)
		testWriteHashField(hash, operation.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func testWriteHashField(writer io.Writer, value string) {
	_, _ = io.WriteString(writer, value)
	_, _ = writer.Write([]byte{0})
}
