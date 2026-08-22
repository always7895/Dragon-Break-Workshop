package transitivemasterrequirements

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/transitivemasterreview"
)

const testHash = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"

func validSource() transitivemasterreview.Document {
	source := transitivemasterreview.Document{
		SchemaVersion:                    transitivemasterreview.DispositionSchemaVersion,
		Provider:                         "nexusmods",
		GameDomain:                       "skyrimspecialedition",
		DependencyFrontierDocumentSHA256: testHash,
		SourceExternalMasterDependencyFrontierSHA256: testHash,
		SourceExternalMasterRequirementsSHA256:       testHash,
		SourcePluginDependencySurfaceSHA256:          testHash,
		DestinationID:                                "modops-dev-0123456789abcdef0123456789abcdef",
		ReviewDocumentSHA256:                         testHash,
		TransitiveDependencies: []transitivemasterreview.TransitiveDisposition{
			{
				Name:           "Dawnguard.esm",
				Disposition:    transitivemasterreview.DispositionExpectedPlatformMaster,
				ReferencedBy:   []string{"ParentA.esm"},
				ReferenceCount: 1,
			},
			{
				Name:           "ExternalOne.esm",
				Disposition:    transitivemasterreview.DispositionExpectedExternalMaster,
				ReferencedBy:   []string{"ParentA.esm", "ParentB.esp"},
				ReferenceCount: 2,
			},
			{
				Name:           "StopMe.esp",
				Disposition:    transitivemasterreview.DispositionBlockDependency,
				ReferencedBy:   []string{"ParentB.esp"},
				ReferenceCount: 1,
			},
		},
		TransitiveFrontierMasterCount:      3,
		TransitiveFrontierReferenceCount:   4,
		ExpectedPlatformMasterCount:        1,
		ExpectedExternalMasterCount:        1,
		BlockedDependencyCount:             1,
		ExactFrontierCoverageReviewed:      true,
		FrontierNameCasingUnambiguous:      true,
		ReviewDecisionsComplete:            true,
		RawReviewRationaleSerialized:       false,
		DependencySetAdmissible:            false,
		FilesystemReadsMade:                false,
		FilesystemWritesMade:               false,
		ProviderCallsMade:                  false,
		NetworkCallsMade:                   false,
		ExternalMasterResolutionAuthorized: false,
		Installation:                       false,
		FormalProfileWrite:                 false,
		ModActivation:                      false,
		LOOTApply:                          false,
		LoadOrderPlanning:                  false,
		LoadOrderApply:                     false,
		RuntimeSupervisorIntegration:       false,
		CloudAutomaticInvocation:           false,
		ProductionScopeIncluded:            false,
		DevelopmentOnly:                    true,
	}
	source.TransitiveMasterDispositionSHA256 = dispositionSHA256(source)
	return source
}

func sourceBytes(t *testing.T, source transitivemasterreview.Document) []byte {
	t.Helper()
	data, err := json.MarshalIndent(source, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	return append(data, '\n')
}

func defaultOptions() Options {
	return Options{MaxTransitiveMasters: 32, MaxMasterReferences: 64}
}

func TestBuildPartitionsRequirementsAndFailsClosedOnBlocked(t *testing.T) {
	source := validSource()
	document, err := Build(sourceBytes(t, source), defaultOptions())
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if document.SchemaVersion != SchemaVersion || document.DependencySetAdmissible {
		t.Fatalf("unexpected output state: %+v", document)
	}
	if len(document.PlatformRequirements) != 1 || len(document.ExternalRequirements) != 1 || len(document.BlockedRequirements) != 1 {
		t.Fatalf("unexpected partition counts: %+v", document)
	}
	if document.PlatformRequirements[0].Name != "Dawnguard.esm" || document.ExternalRequirements[0].Name != "ExternalOne.esm" || document.BlockedRequirements[0].Name != "StopMe.esp" {
		t.Fatalf("unexpected requirement partition: %+v", document)
	}
	if !document.ExactDispositionCoverageRevalidated || !document.TransitiveMasterNameCasingUnambiguous || !document.DeterministicRequirementOrdering || !document.ReadOnlyPlanning {
		t.Fatalf("validation markers not closed: %+v", document)
	}
	if document.ExternalMasterResolutionAuthorized || document.FilesystemReadsMade || document.FilesystemWritesMade || document.ProviderCallsMade || document.NetworkCallsMade || document.Installation || document.FormalProfileWrite || document.ModActivation || document.LOOTApply || document.LoadOrderPlanning || document.LoadOrderApply || document.RuntimeSupervisorIntegration || document.CloudAutomaticInvocation || document.ProductionScopeIncluded || !document.DevelopmentOnly {
		t.Fatalf("safety boundary opened: %+v", document)
	}
	if !validUpperHex64(document.TransitiveMasterRequirementsSHA256) {
		t.Fatalf("invalid requirements identity: %q", document.TransitiveMasterRequirementsSHA256)
	}
}

func TestBuildAdmissibleWhenNoBlockedDependencies(t *testing.T) {
	source := validSource()
	source.TransitiveDependencies = source.TransitiveDependencies[:2]
	source.TransitiveFrontierMasterCount = 2
	source.TransitiveFrontierReferenceCount = 3
	source.BlockedDependencyCount = 0
	source.DependencySetAdmissible = true
	source.TransitiveMasterDispositionSHA256 = dispositionSHA256(source)

	document, err := Build(sourceBytes(t, source), defaultOptions())
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if !document.DependencySetAdmissible || len(document.BlockedRequirements) != 0 {
		t.Fatalf("expected admissible requirement set: %+v", document)
	}
}

func TestBuildRejectsSemanticHashDrift(t *testing.T) {
	source := validSource()
	source.TransitiveDependencies[1].ReferencedBy[1] = "ParentC.esp"
	_, err := Build(sourceBytes(t, source), defaultOptions())
	if !errors.Is(err, ErrDispositionHash) {
		t.Fatalf("Build() error = %v, want ErrDispositionHash", err)
	}
}

func TestBuildRejectsAdmissibilityDrift(t *testing.T) {
	source := validSource()
	source.DependencySetAdmissible = true
	source.TransitiveMasterDispositionSHA256 = dispositionSHA256(source)
	_, err := Build(sourceBytes(t, source), defaultOptions())
	if !errors.Is(err, ErrUnsafeDisposition) {
		t.Fatalf("Build() error = %v, want ErrUnsafeDisposition", err)
	}
}

func TestBuildRejectsCaseAmbiguousOrUnsortedNames(t *testing.T) {
	source := validSource()
	source.TransitiveDependencies[1].Name = "dawnguard.ESM"
	source.TransitiveMasterDispositionSHA256 = dispositionSHA256(source)
	_, err := Build(sourceBytes(t, source), defaultOptions())
	if !errors.Is(err, ErrRequirementIdentity) {
		t.Fatalf("Build() error = %v, want ErrRequirementIdentity", err)
	}
}

func TestBuildRejectsReferenceOrderingDrift(t *testing.T) {
	source := validSource()
	source.TransitiveDependencies[1].ReferencedBy = []string{"ParentB.esp", "ParentA.esm"}
	source.TransitiveMasterDispositionSHA256 = dispositionSHA256(source)
	_, err := Build(sourceBytes(t, source), defaultOptions())
	if !errors.Is(err, ErrRequirementIdentity) {
		t.Fatalf("Build() error = %v, want ErrRequirementIdentity", err)
	}
}

func TestBuildRejectsProductionBoundaryOpening(t *testing.T) {
	source := validSource()
	source.LoadOrderPlanning = true
	source.TransitiveMasterDispositionSHA256 = dispositionSHA256(source)
	_, err := Build(sourceBytes(t, source), defaultOptions())
	if !errors.Is(err, ErrUnsafeDisposition) {
		t.Fatalf("Build() error = %v, want ErrUnsafeDisposition", err)
	}
}

func TestBuildRejectsVerificationLimits(t *testing.T) {
	source := validSource()
	_, err := Build(sourceBytes(t, source), Options{MaxTransitiveMasters: 2, MaxMasterReferences: 64})
	if !errors.Is(err, ErrVerificationLimit) {
		t.Fatalf("Build() error = %v, want ErrVerificationLimit", err)
	}
}

func TestBuildRejectsUnknownInputFields(t *testing.T) {
	source := validSource()
	data := strings.TrimSpace(string(sourceBytes(t, source)))
	data = strings.TrimSuffix(data, "}") + ",\n  \"unexpected\": true\n}\n"
	_, err := Build([]byte(data), defaultOptions())
	if !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("Build() error = %v, want ErrInvalidInput", err)
	}
}

func TestOutputDoesNotSerializeReviewRationaleOrFilesystemRoots(t *testing.T) {
	source := validSource()
	document, err := Build(sourceBytes(t, source), defaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	encoded, err := json.Marshal(document)
	if err != nil {
		t.Fatal(err)
	}
	text := string(encoded)
	if strings.Contains(text, "rationale") || strings.Contains(text, "staging_root") || strings.Contains(text, "destination_root") {
		t.Fatalf("output contains forbidden review/filesystem-root material: %s", text)
	}
}
