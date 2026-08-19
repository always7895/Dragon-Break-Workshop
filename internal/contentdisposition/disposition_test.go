package contentdisposition

import (
	"encoding/json"
	"testing"

	"skyrimmodops/supervisor/internal/stagedcontent"
)

func TestBuildApprovesRequiredReviewAndPreservesSafetyBoundary(t *testing.T) {
	result, err := Build(mustInventory(t), mustReview(t, DecisionApprove, true, false))
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if result.RequiredReviewFileCount != 1 || result.ApprovedReviewFileCount != 1 || result.RejectedReviewFileCount != 0 {
		t.Fatalf("unexpected review counts: %#v", result)
	}
	if !result.AllRequiredReviewsComplete || !result.AllRequiredReviewsApproved {
		t.Fatalf("required reviews should be complete and approved")
	}
	if result.RawReviewRationaleSerialized || result.FilesystemWritesMade || result.ProviderCallsMade || result.NetworkCallsMade ||
		result.Installation || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatalf("safety boundary opened: %#v", result)
	}
}

func TestBuildAcceptsExplicitRejectionButBlocksApprovalState(t *testing.T) {
	result, err := Build(mustInventory(t), mustReview(t, DecisionReject, true, false))
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if result.RejectedReviewFileCount != 1 || result.ApprovedReviewFileCount != 0 || result.AllRequiredReviewsApproved {
		t.Fatalf("rejection was not preserved: %#v", result)
	}
	if result.Installation {
		t.Fatalf("rejection must never authorize installation")
	}
}

func TestBuildRejectsMissingRequiredReview(t *testing.T) {
	if _, err := Build(mustInventory(t), mustReview(t, DecisionApprove, true, true)); err == nil {
		t.Fatalf("expected missing review to fail")
	}
}

func TestBuildRejectsIncompleteReview(t *testing.T) {
	if _, err := Build(mustInventory(t), mustReview(t, DecisionApprove, false, false)); err == nil {
		t.Fatalf("expected incomplete review to fail")
	}
}

func TestBuildRejectsReviewIdentityDrift(t *testing.T) {
	var set ReviewSet
	if err := json.Unmarshal(mustReview(t, DecisionApprove, true, false), &set); err != nil {
		t.Fatal(err)
	}
	set.Records[0].SHA256 = repeatHex("E")
	reviewBytes, err := json.Marshal(set)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := Build(mustInventory(t), reviewBytes); err == nil {
		t.Fatalf("expected identity drift to fail")
	}
}

func TestBuildRejectsReviewForNonRequiredFile(t *testing.T) {
	var set ReviewSet
	if err := json.Unmarshal(mustReview(t, DecisionApprove, true, false), &set); err != nil {
		t.Fatal(err)
	}
	set.Records = append(set.Records, ReviewRecord{
		ArtifactKey:    repeatHex("A"),
		RelativePath:   "Example.esp",
		SHA256:         repeatHex("C"),
		Decision:       DecisionApprove,
		ReviewComplete: true,
		Rationale:      "reviewed",
	})
	reviewBytes, err := json.Marshal(set)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := Build(mustInventory(t), reviewBytes); err == nil {
		t.Fatalf("expected extra review to fail")
	}
}

func mustInventory(t *testing.T) []byte {
	t.Helper()
	inventory := stagedcontent.Inventory{
		SchemaVersion:           stagedcontent.SchemaVersion,
		Provider:                "nexusmods",
		GameDomain:              "skyrimspecialedition",
		StagingTreeSealSHA256:   repeatHex("1"),
		SourceStagingTreeSHA256: repeatHex("2"),
		Entries: []stagedcontent.EntryInventory{{
			CandidateID:         "nexus:skyrimspecialedition:42",
			GameScopedID:        42,
			FileID:              420,
			ArtifactKey:         repeatHex("A"),
			StagingRelativeRoot: repeatHex("A"),
			Files: []stagedcontent.FileInventory{
				{
					RelativePath:         "Example.esp",
					SizeBytes:            10,
					SHA256:               repeatHex("C"),
					Category:             stagedcontent.CategoryGamePlugin,
					PEMagicPresent:       false,
					ExecutableExtension:  false,
					InstallerControlFile: false,
					ManualReviewRequired: false,
				},
				{
					RelativePath:         "SKSE/Plugins/example.dll",
					SizeBytes:            20,
					SHA256:               repeatHex("D"),
					Category:             stagedcontent.CategoryNativePE,
					PEMagicPresent:       true,
					ExecutableExtension:  true,
					InstallerControlFile: false,
					ManualReviewRequired: true,
				},
			},
		}},
		VerifiedFileCount:                     2,
		VerifiedBytes:                         30,
		NativePEFileCount:                     1,
		GamePluginFileCount:                   1,
		InstallerControlFileCount:             0,
		HostScriptFileCount:                   0,
		HostPackageFileCount:                  0,
		UnknownFileCount:                      0,
		ManualReviewFileCount:                 1,
		ContentInventorySHA256:                repeatHex("B"),
		ExactCoverageVerified:                 true,
		FileIdentityRechecked:                 true,
		NativePEMagicChecked:                  true,
		ExecutableExtensionConsistencyChecked: true,
		InstallerControlMetadataChecked:       true,
		FilesystemReadsMade:                   true,
		FilesystemWritesMade:                  false,
		ProviderCallsMade:                     false,
		NetworkCallsMade:                      false,
		Installation:                          false,
		FormalProfileWrite:                    false,
		ModActivation:                         false,
		LOOTApply:                             false,
		LoadOrderApply:                        false,
		CloudAutomaticInvocation:              false,
	}
	data, err := json.Marshal(inventory)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func mustReview(t *testing.T, decision string, complete bool, omit bool) []byte {
	t.Helper()
	records := []ReviewRecord{{
		ArtifactKey:    repeatHex("A"),
		RelativePath:   "SKSE/Plugins/example.dll",
		SHA256:         repeatHex("D"),
		Decision:       decision,
		ReviewComplete: complete,
		Rationale:      "reviewed native code identity",
	}}
	if omit {
		records = nil
	}
	set := ReviewSet{
		SchemaVersion:          ReviewSchemaVersion,
		GameDomain:             "skyrimspecialedition",
		ContentInventorySHA256: repeatHex("B"),
		Records:                records,
	}
	data, err := json.Marshal(set)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func repeatHex(value string) string {
	out := ""
	for len(out) < 64 {
		out += value
	}
	return out[:64]
}
