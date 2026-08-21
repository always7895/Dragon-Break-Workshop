package externalmasterrequirements

import (
	"encoding/json"
	"errors"
	"testing"
)

func TestBuildRequirementsAdmissible(t *testing.T) {
	source := validSource()
	data := encodeSource(t, source)
	doc, err := Build(data, Options{MaxDistinctExternalMasters: 16, MaxMasterReferences: 32})
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if !doc.DependencySetAdmissible || len(doc.PlatformRequirements) != 1 || len(doc.ExternalRequirements) != 1 || len(doc.BlockedRequirements) != 0 {
		t.Fatalf("unexpected requirement partition: %+v", doc)
	}
	if doc.ExternalMasterResolutionAuthorized || doc.FilesystemReadsMade || doc.FilesystemWritesMade || doc.Installation || doc.LoadOrderPlanning || !doc.DevelopmentOnly {
		t.Fatalf("safety boundary opened: %+v", doc)
	}
	if !validUpperHex64(doc.SourceDispositionDocumentSHA256) || !validUpperHex64(doc.ExternalMasterRequirementsSHA256) {
		t.Fatalf("missing deterministic identities: %+v", doc)
	}
}

func TestBuildRequirementsBlockedIsNotAdmissible(t *testing.T) {
	source := validSource()
	source.ExternalMasters[0].Disposition = DispositionBlockDependency
	source.ExpectedExternalMasterCount = 0
	source.BlockedExternalMasterCount = 1
	data := encodeSource(t, source)
	doc, err := Build(data, Options{MaxDistinctExternalMasters: 16, MaxMasterReferences: 32})
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if doc.DependencySetAdmissible || len(doc.BlockedRequirements) != 1 {
		t.Fatalf("blocked dependency was admitted: %+v", doc)
	}
}

func TestBuildRejectsDispositionHashDrift(t *testing.T) {
	source := validSource()
	source.ExternalMasterDispositionSHA256 = hex64('F')
	_, err := Build(mustJSON(t, source), Options{MaxDistinctExternalMasters: 16, MaxMasterReferences: 32})
	if !errors.Is(err, ErrDispositionHash) {
		t.Fatalf("Build() error = %v, want %v", err, ErrDispositionHash)
	}
}

func TestBuildRejectsCountMismatch(t *testing.T) {
	source := validSource()
	source.ExternalMasterReferenceCount++
	data := encodeSource(t, source)
	_, err := Build(data, Options{MaxDistinctExternalMasters: 16, MaxMasterReferences: 32})
	if !errors.Is(err, ErrRequirementIdentity) {
		t.Fatalf("Build() error = %v, want %v", err, ErrRequirementIdentity)
	}
}

func TestBuildRejectsCaseAmbiguousMasterNames(t *testing.T) {
	source := validSource()
	source.ExternalMasters[1].Name = "SKYRIM.ESM"
	source.ExternalMasters[1].Disposition = DispositionExpectedExternalMaster
	source.ExpectedPlatformMasterCount = 1
	source.ExpectedExternalMasterCount = 1
	source.ExternalMasters[0].Name = "Skyrim.esm"
	source.ExternalMasters[0].ReferencedBy = []string{"A.esp"}
	source.ExternalMasters[0].ReferenceCount = 1
	source.ExternalMasters[1].ReferencedBy = []string{"B.esp"}
	source.ExternalMasters[1].ReferenceCount = 1
	source.ExternalMasterReferenceCount = 2
	source.ExternalMasterDispositionSHA256 = dispositionSHA256(source)
	_, err := Build(mustJSON(t, source), Options{MaxDistinctExternalMasters: 16, MaxMasterReferences: 32})
	if !errors.Is(err, ErrRequirementIdentity) {
		t.Fatalf("Build() error = %v, want %v", err, ErrRequirementIdentity)
	}
}

func TestBuildRejectsUnsafeReferencePath(t *testing.T) {
	source := validSource()
	source.ExternalMasters[0].ReferencedBy = []string{"../escape.esp"}
	source.ExternalMasterDispositionSHA256 = dispositionSHA256(source)
	_, err := Build(mustJSON(t, source), Options{MaxDistinctExternalMasters: 16, MaxMasterReferences: 32})
	if !errors.Is(err, ErrUnsafeDisposition) {
		t.Fatalf("Build() error = %v, want %v", err, ErrUnsafeDisposition)
	}
}

func TestBuildRejectsOpenedSafetyBoundary(t *testing.T) {
	source := validSource()
	source.ExternalMasterResolutionAuthorized = true
	source.ExternalMasterDispositionSHA256 = dispositionSHA256(source)
	_, err := Build(mustJSON(t, source), Options{MaxDistinctExternalMasters: 16, MaxMasterReferences: 32})
	if !errors.Is(err, ErrUnsafeDisposition) {
		t.Fatalf("Build() error = %v, want %v", err, ErrUnsafeDisposition)
	}
}

func TestBuildRejectsVerificationLimit(t *testing.T) {
	source := validSource()
	data := encodeSource(t, source)
	_, err := Build(data, Options{MaxDistinctExternalMasters: 1, MaxMasterReferences: 32})
	if !errors.Is(err, ErrVerificationLimit) {
		t.Fatalf("Build() error = %v, want %v", err, ErrVerificationLimit)
	}
}

func validSource() SourceDisposition {
	source := SourceDisposition{
		SchemaVersion:                         dispositionSchemaVersion,
		Provider:                              providerNexusMods,
		GameDomain:                            "skyrimspecialedition",
		PluginDependencySurfaceDocumentSHA256: hex64('A'),
		SourcePluginDependencySurfaceSHA256:   hex64('B'),
		DestinationID:                         "modops-dev-0123456789abcdef0123456789abcdef",
		ReviewDocumentSHA256:                  hex64('C'),
		ExternalMasters: []MasterDisposition{
			{Name: "External.esm", Disposition: DispositionExpectedExternalMaster, ReferencedBy: []string{"mods/B.esp"}, ReferenceCount: 1},
			{Name: "Skyrim.esm", Disposition: DispositionExpectedPlatformMaster, ReferencedBy: []string{"mods/A.esp"}, ReferenceCount: 1},
		},
		DistinctExternalMasterCount:         2,
		ExternalMasterReferenceCount:        2,
		ExpectedPlatformMasterCount:         1,
		ExpectedExternalMasterCount:         1,
		BlockedExternalMasterCount:          0,
		ExactExternalMasterCoverageReviewed: true,
		ExternalMasterNameCasingUnambiguous: true,
		ReviewDecisionsComplete:             true,
		RawReviewRationaleSerialized:        false,
		ExternalMasterResolutionAuthorized:  false,
		ReadOnlyReview:                      true,
		FilesystemReadsMade:                 false,
		FilesystemWritesMade:                false,
		ProviderCallsMade:                   false,
		NetworkCallsMade:                    false,
		Installation:                        false,
		FormalProfileWrite:                  false,
		ModActivation:                       false,
		LOOTApply:                           false,
		LoadOrderPlanning:                   false,
		LoadOrderApply:                      false,
		RuntimeSupervisorIntegration:        false,
		CloudAutomaticInvocation:            false,
		ProductionScopeIncluded:             false,
		DevelopmentOnly:                     true,
	}
	source.ExternalMasterDispositionSHA256 = dispositionSHA256(source)
	return source
}

func encodeSource(t *testing.T, source SourceDisposition) []byte {
	t.Helper()
	source.ExternalMasterDispositionSHA256 = dispositionSHA256(source)
	return mustJSON(t, source)
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func hex64(r byte) string {
	value := make([]byte, 64)
	for i := range value {
		value[i] = r
	}
	return string(value)
}
