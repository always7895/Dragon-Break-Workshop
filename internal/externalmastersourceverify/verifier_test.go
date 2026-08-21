package externalmastersourceverify

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmasterrequirements"
	"skyrimmodops/supervisor/internal/externalmastersourcebinding"
)

func TestVerifyExternalMasterSourceSuccess(t *testing.T) {
	root, sourceBytes, content := validFixture(t)
	document, err := Verify(sourceBytes, Options{
		StagingRoot:           root,
		MaxExternalMasters:    16,
		MaxMasterReferences:   32,
		MaxSourceBytes:        1 << 20,
		MaxTotalVerifiedBytes: 4 << 20,
	})
	if err != nil {
		t.Fatalf("Verify() error = %v", err)
	}
	if !document.ExactBoundSourceCoverageVerified || !document.StagedSourceBytesVerified || !document.SourcePathResolutionValidated || !document.SourceSymlinksAndSpecialFilesRejected || !document.DependencySetAdmissible {
		t.Fatalf("verification flags not closed-success: %+v", document)
	}
	if document.ExternalMasterResolutionAuthorized || document.FilesystemWritesMade || document.ProviderCallsMade || document.NetworkCallsMade || document.Installation || document.FormalProfileWrite || document.ModActivation || document.LOOTApply || document.LoadOrderPlanning || document.LoadOrderApply || document.RuntimeSupervisorIntegration || document.CloudAutomaticInvocation || document.ProductionScopeIncluded || !document.DevelopmentOnly {
		t.Fatalf("unsafe capability opened: %+v", document)
	}
	if !document.FilesystemReadsMade || !document.ReadOnlyVerification {
		t.Fatalf("read-only filesystem evidence missing: %+v", document)
	}
	if len(document.VerifiedExternalMasters) != 1 || document.VerifiedExternalMasterCount != 1 || document.VerifiedSourceBytes != int64(len(content)) || !document.VerifiedExternalMasters[0].SourceBytesVerified {
		t.Fatalf("unexpected verified source summary: %+v", document)
	}
	encoded, err := json.Marshal(document)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), root) || strings.Contains(string(encoded), filepath.ToSlash(root)) {
		t.Fatalf("absolute staging root leaked into output: %s", encoded)
	}
}

func TestVerifyRejectsSameSizeContentDrift(t *testing.T) {
	root, sourceBytes, content := validFixture(t)
	file := filepath.Join(root, strings.Repeat("A", 64), "masters", "Example.esm")
	mutated := append([]byte(nil), content...)
	mutated[0] ^= 0x01
	if err := os.WriteFile(file, mutated, 0o600); err != nil {
		t.Fatal(err)
	}
	_, err := Verify(sourceBytes, defaultOptions(root))
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func TestVerifyRejectsMissingSource(t *testing.T) {
	root, sourceBytes, _ := validFixture(t)
	file := filepath.Join(root, strings.Repeat("A", 64), "masters", "Example.esm")
	if err := os.Remove(file); err != nil {
		t.Fatal(err)
	}
	_, err := Verify(sourceBytes, defaultOptions(root))
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func TestVerifyRejectsBindingSemanticHashDrift(t *testing.T) {
	root, sourceBytes, _ := validFixture(t)
	var source externalmastersourcebinding.Document
	if err := json.Unmarshal(sourceBytes, &source); err != nil {
		t.Fatal(err)
	}
	source.ExternalMasterSourceBindingSHA256 = strings.Repeat("F", 64)
	corrupt, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Verify(corrupt, defaultOptions(root))
	if !errors.Is(err, ErrBindingHash) {
		t.Fatalf("expected ErrBindingHash, got %v", err)
	}
}

func TestVerifyRejectsUpstreamAlreadyVerifiedClaim(t *testing.T) {
	root, sourceBytes, _ := validFixture(t)
	var source externalmastersourcebinding.Document
	if err := json.Unmarshal(sourceBytes, &source); err != nil {
		t.Fatal(err)
	}
	source.StagedSourceBytesVerified = true
	source.ExternalMasterSourceBindingSHA256 = sourceBindingSHA256(source)
	corrupt, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Verify(corrupt, defaultOptions(root))
	if !errors.Is(err, ErrUnsafeBinding) {
		t.Fatalf("expected ErrUnsafeBinding, got %v", err)
	}
}

func TestVerifyRejectsUnsafeRelativePath(t *testing.T) {
	root, sourceBytes, _ := validFixture(t)
	var source externalmastersourcebinding.Document
	if err := json.Unmarshal(sourceBytes, &source); err != nil {
		t.Fatal(err)
	}
	source.ExternalBindings[0].RelativePath = "../Example.esm"
	source.ExternalMasterSourceBindingSHA256 = sourceBindingSHA256(source)
	corrupt, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Verify(corrupt, defaultOptions(root))
	if !errors.Is(err, ErrUnsafeBinding) {
		t.Fatalf("expected ErrUnsafeBinding, got %v", err)
	}
}

func TestVerifyRejectsAggregateLimit(t *testing.T) {
	root, sourceBytes, content := validFixture(t)
	options := defaultOptions(root)
	options.MaxTotalVerifiedBytes = int64(len(content) - 1)
	_, err := Verify(sourceBytes, options)
	if !errors.Is(err, ErrVerificationLimit) {
		t.Fatalf("expected ErrVerificationLimit, got %v", err)
	}
}

func TestVerifyRejectsRelativeStagingRoot(t *testing.T) {
	_, sourceBytes, _ := validFixture(t)
	_, err := Verify(sourceBytes, Options{
		StagingRoot:           "relative-staging-root",
		MaxExternalMasters:    16,
		MaxMasterReferences:   32,
		MaxSourceBytes:        1 << 20,
		MaxTotalVerifiedBytes: 4 << 20,
	})
	if !errors.Is(err, ErrVerificationLimit) {
		t.Fatalf("expected ErrVerificationLimit, got %v", err)
	}
}

func TestVerifyRejectsSymlinkedSourceWhenSupported(t *testing.T) {
	root, sourceBytes, content := validFixture(t)
	file := filepath.Join(root, strings.Repeat("A", 64), "masters", "Example.esm")
	target := filepath.Join(root, "target.esm")
	if err := os.WriteFile(target, content, 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(file); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(target, file); err != nil {
		t.Skipf("symlink creation unavailable: %v", err)
	}
	_, err := Verify(sourceBytes, defaultOptions(root))
	if !errors.Is(err, ErrSourceIdentity) && !errors.Is(err, ErrStagingPathRedirect) {
		t.Fatalf("expected fail-closed symlink rejection, got %v", err)
	}
}

func validFixture(t *testing.T) (string, []byte, []byte) {
	t.Helper()
	root := t.TempDir()
	artifactKey := strings.Repeat("A", 64)
	relativePath := "masters/Example.esm"
	content := []byte("TES4 synthetic external master bytes")
	folder := filepath.Join(root, artifactKey, "masters")
	if err := os.MkdirAll(folder, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(folder, "Example.esm"), content, 0o600); err != nil {
		t.Fatal(err)
	}

	source := externalmastersourcebinding.Document{
		SchemaVersion:                          externalmastersourcebinding.SchemaVersion,
		Provider:                               providerNexusMods,
		GameDomain:                             "skyrimspecialedition",
		SourceRequirementsDocumentSHA256:       strings.Repeat("1", 64),
		SourceExternalMasterRequirementsSHA256: strings.Repeat("2", 64),
		SourcePluginDependencySurfaceSHA256:    strings.Repeat("3", 64),
		DestinationID:                          "modops-dev-0123456789abcdef0123456789abcdef",
		ReviewDocumentSHA256:                   strings.Repeat("4", 64),
		PlatformRequirements: []externalmasterrequirements.MasterRequirement{
			{Name: "Skyrim.esm", ReferencedBy: []string{"Data/Example.esp"}, ReferenceCount: 1},
		},
		ExternalBindings: []externalmastersourcebinding.SourceBinding{
			{
				MasterName:     "Example.esm",
				ReferencedBy:   []string{"Data/Example.esp"},
				ReferenceCount: 1,
				Decision:       externalmastersourcebinding.DecisionBindStagedSource,
				SourceBound:    true,
				CandidateID:    "candidate-example",
				ArtifactKey:    artifactKey,
				RelativePath:   relativePath,
				SizeBytes:      int64(len(content)),
				SHA256:         hashUpper(content),
			},
		},
		ExpectedPlatformMasterCount:              1,
		ExpectedExternalMasterCount:              1,
		UpstreamBlockedExternalMasterCount:       0,
		BoundExternalMasterCount:                 1,
		ReviewBlockedExternalMasterCount:         0,
		ExternalMasterReferenceCount:             2,
		BoundSourceBytes:                         int64(len(content)),
		ExactExternalRequirementCoverageReviewed: true,
		SourceIdentityBindingsComplete:           true,
		RawReviewRationaleSerialized:             false,
		StagedSourceBytesVerified:                false,
		DependencySetAdmissible:                  true,
		ExternalMasterResolutionAuthorized:       false,
		ReadOnlyReview:                           true,
		FilesystemReadsMade:                      false,
		FilesystemWritesMade:                     false,
		ProviderCallsMade:                        false,
		NetworkCallsMade:                         false,
		Installation:                             false,
		FormalProfileWrite:                       false,
		ModActivation:                            false,
		LOOTApply:                                false,
		LoadOrderPlanning:                        false,
		LoadOrderApply:                           false,
		RuntimeSupervisorIntegration:             false,
		CloudAutomaticInvocation:                 false,
		ProductionScopeIncluded:                  false,
		DevelopmentOnly:                          true,
	}
	source.ExternalMasterSourceBindingSHA256 = sourceBindingSHA256(source)
	encoded, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	return root, encoded, content
}

func defaultOptions(root string) Options {
	return Options{
		StagingRoot:           root,
		MaxExternalMasters:    16,
		MaxMasterReferences:   32,
		MaxSourceBytes:        1 << 20,
		MaxTotalVerifiedBytes: 4 << 20,
	}
}

func hashUpper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
