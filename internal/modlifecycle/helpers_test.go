package modlifecycle

import "strings"

func testSHA(ch byte) string {
	return strings.Repeat(string(ch), 64)
}

func baseState(id, lineage, version string, hashByte byte) ModState {
	return ModState{
		ID:                       id,
		LineageID:                lineage,
		Version:                  version,
		Provider:                 "nexus",
		ProviderModID:            "mod-100",
		ProviderFileID:           "file-200",
		ArchiveSHA256:            testSHA(hashByte + 1),
		ContentSHA256:            testSHA(hashByte),
		RuntimeKey:               "runtime-se",
		SKSEKey:                  "skse-se",
		ABIKey:                   "abi-se",
		MaintenanceState:         "maintained",
		MaintenanceEvidence:      testSHA('A'),
		MaintenanceObservedAtUTC: "2026-08-24T00:00:00Z",
		Features:                 []string{"feature-a", "feature-b"},
	}
}

func completeMigration() MigrationEvidence {
	return MigrationEvidence{
		ReviewSHA256:                  testSHA('D'),
		LineageEvidenceSHA256:         testSHA('E'),
		VersionEvidenceSHA256:         testSHA('F'),
		CompatibilityEvidenceSHA256:   testSHA('1'),
		CandidateVersionVerifiedNewer: true,
		MaintenanceEvidenceCurrent:    true,
		DependencyClosureComplete:     true,
		PatchCoverageComplete:         true,
		TranslationCoverageComplete:   true,
		GeneratedOutputsRegenerated:   true,
		MCMMigrationComplete:          true,
		RuntimeCompatibilityComplete:  true,
		RollbackPlanComplete:          true,
		SaveCompatibility:             "not_applicable",
	}
}
