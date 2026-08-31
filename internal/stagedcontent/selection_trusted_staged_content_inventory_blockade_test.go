package stagedcontent

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/downloadplan"
	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/nexusresolver"
	"skyrimmodops/supervisor/internal/proposalpipeline"
	"skyrimmodops/supervisor/internal/quarantinedownload"
	"skyrimmodops/supervisor/internal/quarantineextract"
	"skyrimmodops/supervisor/internal/quarantineverify"
	"skyrimmodops/supervisor/internal/stagingverify"
)

func TestSelectionTrustedStagedContentInventoryBlockadeRequiresExactStagingVerificationBlockadeAndDeniesAuthority(t *testing.T) {
	inputs := selectionTrustedStagedContentInventoryBlockadeFixture(t)
	result, err := BuildSelectionTrustedStagedContentInventoryBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedStagedContentInventoryBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.SchemaVersion != SelectionTrustedStagedContentInventoryBlockadeSchemaVersion ||
		result.StagingVerificationBindingSHA256 != inputs.VerificationBlockade.BindingSHA256 ||
		result.QuarantineExtractionBindingSHA256 != inputs.VerificationBlockade.QuarantineExtractionBindingSHA256 ||
		result.QuarantineVerificationBindingSHA256 != inputs.VerificationBlockade.QuarantineVerificationBindingSHA256 ||
		result.DownloadExecutionBlockadeBindingSHA256 != inputs.VerificationBlockade.DownloadExecutionBlockadeBindingSHA256 ||
		result.SelectionTrustedPlanBindingSHA256 != inputs.VerificationBlockade.SelectionTrustedPlanBindingSHA256 ||
		result.FileSelectionEvidenceTrustBindingSHA256 != inputs.VerificationBlockade.FileSelectionEvidenceTrustBindingSHA256 ||
		result.DownloadPlanDocumentSHA256 != inputs.VerificationBlockade.DownloadPlanDocumentSHA256 ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly ||
		!result.Blocked || result.BlockReason != SelectionTrustedStagedContentInventoryBlockadeReason ||
		result.BindingSHA256 == "" || selectionTrustedStagedContentInventoryAuthorityOpen(result) {
		t.Fatalf("staged content inventory blockade widened authority or drifted identity: %#v", result)
	}
}

func TestSelectionTrustedStagedContentInventoryBlockadeRejectsMissingOrDriftedStagingVerificationBlockade(t *testing.T) {
	for name, mutate := range map[string]func(*SelectionTrustedStagedContentInventoryBlockadeInputs){
		"missing": func(inputs *SelectionTrustedStagedContentInventoryBlockadeInputs) {
			inputs.VerificationBlockade = stagingverify.SelectionTrustedStagingVerificationBlockade{}
		},
		"identity": func(inputs *SelectionTrustedStagedContentInventoryBlockadeInputs) {
			inputs.VerificationBlockade.BindingSHA256 = strings.Repeat("F", 64)
		},
		"authority": func(inputs *SelectionTrustedStagedContentInventoryBlockadeInputs) {
			inputs.VerificationBlockade.StagingTreeWalkAuthorized = true
		},
	} {
		inputs := selectionTrustedStagedContentInventoryBlockadeFixture(t)
		mutate(&inputs)
		if _, err := BuildSelectionTrustedStagedContentInventoryBlockade(inputs); err == nil {
			t.Fatalf("%s staging verification blockade admitted", name)
		}
	}
}

func TestSelectionTrustedStagedContentInventoryBlockadeRejectsReplayedStagingVerificationInputs(t *testing.T) {
	inputs := selectionTrustedStagedContentInventoryBlockadeFixture(t)
	planBytes := &inputs.VerificationBlockadeInputs.ExtractionBlockadeInputs.VerificationBlockadeInputs.DownloadBlockadeInputs.PlanBytes
	*planBytes = append([]byte(nil), (*planBytes)...)
	(*planBytes)[0] = ' '
	if _, err := BuildSelectionTrustedStagedContentInventoryBlockade(inputs); err == nil {
		t.Fatal("replayed or drifted staging verification inputs admitted")
	}
}

func TestSelectionTrustedStagedContentInventoryBlockadeRejectsInventoryTreeWalkInspectionOrFilesystemAuthority(t *testing.T) {
	inputs := selectionTrustedStagedContentInventoryBlockadeFixture(t)
	result, err := BuildSelectionTrustedStagedContentInventoryBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	for name, mutate := range map[string]func(*SelectionTrustedStagedContentInventoryBlockade){
		"inventory": func(candidate *SelectionTrustedStagedContentInventoryBlockade) {
			candidate.StagedContentInventoryAuthorized = true
		},
		"tree walk": func(candidate *SelectionTrustedStagedContentInventoryBlockade) {
			candidate.StagingTreeWalkAuthorized = true
		},
		"file inspection": func(candidate *SelectionTrustedStagedContentInventoryBlockade) {
			candidate.StagedFileInspectionAuthorized = true
		},
		"classification": func(candidate *SelectionTrustedStagedContentInventoryBlockade) {
			candidate.ContentClassificationAuthorized = true
		},
		"filesystem read": func(candidate *SelectionTrustedStagedContentInventoryBlockade) {
			candidate.FilesystemReadsAuthorized = true
		},
		"filesystem write": func(candidate *SelectionTrustedStagedContentInventoryBlockade) {
			candidate.FilesystemWritesAuthorized = true
		},
	} {
		candidate := result
		mutate(&candidate)
		if err := ValidateSelectionTrustedStagedContentInventoryBlockade(candidate, inputs); err == nil {
			t.Fatalf("%s authority drift validated", name)
		}
	}
}

func TestSelectionTrustedStagedContentInventoryBlockadePreservesHistoricalBuildAPIWithoutInvocation(t *testing.T) {
	var historicalBuild func([]byte, Options) (Inventory, error) = Build
	if historicalBuild == nil {
		t.Fatal("historical staged content inventory API disappeared")
	}
}

func selectionTrustedStagedContentInventoryBlockadeFixture(t *testing.T) SelectionTrustedStagedContentInventoryBlockadeInputs {
	t.Helper()
	extractionInputs := stagingExtractionBlockadeFixture(t)
	extractionBlockade, err := quarantineextract.BuildSelectionTrustedExtractionBlockade(extractionInputs)
	if err != nil {
		t.Fatal(err)
	}
	verificationInputs := stagingverify.SelectionTrustedStagingVerificationBlockadeInputs{
		ExtractionBlockade:       extractionBlockade,
		ExtractionBlockadeInputs: extractionInputs,
	}
	verificationBlockade, err := stagingverify.BuildSelectionTrustedStagingVerificationBlockade(verificationInputs)
	if err != nil {
		t.Fatal(err)
	}
	return SelectionTrustedStagedContentInventoryBlockadeInputs{
		VerificationBlockade:       verificationBlockade,
		VerificationBlockadeInputs: verificationInputs,
	}
}

func stagingExtractionBlockadeFixture(t *testing.T) quarantineextract.SelectionTrustedExtractionBlockadeInputs {
	t.Helper()
	verificationInputs := extractionVerificationBlockadeFixture(t)
	verificationBlockade, err := quarantineverify.BuildSelectionTrustedVerificationBlockade(verificationInputs)
	if err != nil {
		t.Fatal(err)
	}
	return quarantineextract.SelectionTrustedExtractionBlockadeInputs{
		VerificationBlockade:       verificationBlockade,
		VerificationBlockadeInputs: verificationInputs,
	}
}

func extractionVerificationBlockadeFixture(t *testing.T) quarantineverify.SelectionTrustedVerificationBlockadeInputs {
	t.Helper()
	baseInputs := verificationBlockadeAdaptiveTrustedPlanFixture(t)
	adaptivePlan, err := downloadplan.BuildAdaptiveTrustedPlan(baseInputs)
	if err != nil {
		t.Fatal(err)
	}
	manifestInputs := acquisitionmanifest.AdaptiveSelectionTrustedManifestInputs{
		Manifest:                   baseInputs.AdaptiveManifest,
		Admission:                  baseInputs.Admission,
		Envelope:                   baseInputs.Envelope,
		AdaptiveEvidenceTrust:      baseInputs.AdaptiveEvidenceTrust,
		HardwareProfile:            baseInputs.HardwareProfile,
		Catalog:                    baseInputs.Catalog,
		AdaptiveRequest:            baseInputs.AdaptiveRequest,
		AdaptiveEvidence:           baseInputs.AdaptiveEvidence,
		AdaptiveProposal:           baseInputs.AdaptiveProposal,
		FileSelectionEvidenceTrust: baseInputs.ManifestEvidenceTrust,
		EvaluationUnix:             baseInputs.ManifestEvaluationUnix,
		ProposalBytes:              baseInputs.ProposalBytes,
		SelectionBytes:             baseInputs.SelectionBytes,
	}
	selectionTrustedManifest, err := acquisitionmanifest.BuildAdaptiveSelectionTrustedManifest(manifestInputs)
	if err != nil {
		t.Fatal(err)
	}
	trustedInputs := downloadplan.AdaptiveSelectionTrustedPlanInputs{
		Plan:                           adaptivePlan,
		PlanInputs:                     baseInputs,
		SelectionTrustedManifest:       selectionTrustedManifest,
		SelectionTrustedManifestInputs: manifestInputs,
	}
	trustedPlan, err := downloadplan.BuildAdaptiveSelectionTrustedPlan(trustedInputs)
	if err != nil {
		t.Fatal(err)
	}
	downloadInputs := quarantinedownload.AdaptiveSelectionTrustedExecutionBlockadeInputs{
		TrustedPlan:       trustedPlan,
		TrustedPlanInputs: trustedInputs,
		PlanBytes:         verificationBlockadeJSON(t, trustedPlan.Plan.Plan),
	}
	downloadBlockade, err := quarantinedownload.BuildAdaptiveSelectionTrustedExecutionBlockade(downloadInputs)
	if err != nil {
		t.Fatal(err)
	}
	return quarantineverify.SelectionTrustedVerificationBlockadeInputs{
		DownloadBlockade:       downloadBlockade,
		DownloadBlockadeInputs: downloadInputs,
	}
}

func verificationBlockadeAdaptiveTrustedPlanFixture(t *testing.T) downloadplan.AdaptiveTrustedPlanInputs {
	t.Helper()
	const manifestEvaluationUnix int64 = 1000
	const linkEvaluationUnix int64 = 2000
	candidateID := "nexus:skyrimspecialedition:10"
	profile := verificationBlockadeProfile()
	catalog := modlistplanner.Catalog{
		SchemaVersion: modlistplanner.CatalogSchemaVersion,
		Candidates: []modlistplanner.Candidate{{
			ID: candidateID, Name: "Candidate", QualityScore: 1000,
			VRAMBytes: 1, RAMBytes: 1, InstallBytes: 1, CPULoadWeight: 1,
			PluginClass: modlistplanner.PluginNone, PlayerVisibleText: true, ZHTWReady: true,
		}},
	}
	evidence := []modlistplanner.AdaptiveEvidence{{
		CandidateID: candidateID, FeatureKeys: []string{"feature"},
		MaintenanceState: "maintained", MaintenanceScore: 900,
		MaintenanceEvidenceSHA256: strings.Repeat("A", 64), MaintenanceEvidenceCurrent: true,
		DependencyClosureComplete: true, ConflictClosureComplete: true, PatchClosureComplete: true,
		ReviewedHandlingComplete: true, RuntimeCompatibilityComplete: true,
		NativeABICompatibilityComplete: true, GeneratorOutputsComplete: true,
		MCMSettingsPlanComplete: true, RequiredLocalizationResourcesComplete: true,
		SaveCompatibilityAdmissible: true,
	}}
	request := modlistplanner.AdaptiveRequest{
		SchemaVersion:    modlistplanner.AdaptiveRequestSchemaVersion,
		PlanMode:         modlistplanner.AdaptivePlanModeCapacityProbe,
		RequestedCeiling: 1, FullPluginBudget: 254, LightPluginBudget: 4096,
	}
	adaptiveProposal, err := modlistplanner.PlanAdaptive(profile, catalog, request, evidence)
	if err != nil {
		t.Fatal(err)
	}
	adaptivePolicy, err := modlistplanner.SealAdaptiveAdmissionEvidenceTrustPolicy(modlistplanner.AdaptiveAdmissionEvidenceTrustPolicy{
		SchemaVersion:   modlistplanner.AdaptiveAdmissionEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("3", 64)}, MaximumTTLSeconds: 500,
	})
	if err != nil {
		t.Fatal(err)
	}
	adaptiveAttestations := make([]modlistplanner.AdaptiveAdmissionEvidenceAttestation, 0, 2)
	for _, subject := range []struct{ subjectType, claim string }{
		{modlistplanner.AdaptiveAdmissionClaimSubject, verificationBlockadeValueSHA256(evidence[0])},
		{modlistplanner.AdaptiveMaintenanceEvidenceSubject, evidence[0].MaintenanceEvidenceSHA256},
	} {
		sealed, err := modlistplanner.SealAdaptiveAdmissionEvidenceAttestation(adaptivePolicy, modlistplanner.AdaptiveAdmissionEvidenceAttestation{
			SubjectType: subject.subjectType, CandidateID: candidateID, ClaimSHA256: subject.claim,
			ProducerSHA256: strings.Repeat("2", 64), ReviewerSHA256: strings.Repeat("3", 64),
			CompletedUnix: 900, ReviewedUnix: 950, ExpiresUnix: 1100, IndependentReview: true,
		})
		if err != nil {
			t.Fatal(err)
		}
		adaptiveAttestations = append(adaptiveAttestations, sealed)
	}
	adaptiveTrust, err := modlistplanner.BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, adaptiveProposal, manifestEvaluationUnix, adaptivePolicy, adaptiveAttestations)
	if err != nil {
		t.Fatal(err)
	}
	envelope, err := modlistplanner.BuildAdaptiveTrustedProposalEnvelope(adaptiveTrust, profile, catalog, request, evidence, adaptiveProposal, manifestEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	admission, err := proposalpipeline.BuildAdaptiveTrustedAdmission(envelope, adaptiveTrust, profile, catalog, request, evidence, adaptiveProposal, manifestEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	legacyProposal := proposalpipeline.Result{
		SchemaVersion: proposalpipeline.SchemaVersion,
		Proposal: modlistplanner.Proposal{
			SchemaVersion: modlistplanner.ProposalSchemaVersion,
			Selected:      adaptiveProposal.Selected, ProposalOnly: true,
		},
		ProposalOnly: true,
	}
	proposalBytes := verificationBlockadeJSON(t, legacyProposal)
	selection := acquisitionmanifest.SelectionSet{
		SchemaVersion: acquisitionmanifest.SelectionSchemaVersion,
		GameDomain:    "skyrimspecialedition",
		Records: []acquisitionmanifest.SelectionRecord{{
			GameScopedID: 10, FileID: 1001, FileName: "candidate.7z", Version: "1.0", ReviewComplete: true,
		}},
	}
	selectionBytes := verificationBlockadeJSON(t, selection)
	adaptiveManifest, err := acquisitionmanifest.BuildAdaptiveTrustedManifest(admission, envelope, adaptiveTrust, profile, catalog, request, evidence, adaptiveProposal, manifestEvaluationUnix, proposalBytes, selectionBytes)
	if err != nil {
		t.Fatal(err)
	}
	manifestBytes := verificationBlockadeJSON(t, adaptiveManifest.Manifest)

	manifestPolicy, err := acquisitionmanifest.SealAcquisitionFileSelectionEvidenceTrustPolicy(acquisitionmanifest.AcquisitionFileSelectionEvidenceTrustPolicy{
		SchemaVersion:   acquisitionmanifest.AcquisitionFileSelectionEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256: strings.Repeat("4", 64), TrustedProducerSHA256: []string{strings.Repeat("5", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("6", 64)}, MaximumTTLSeconds: 500,
	})
	if err != nil {
		t.Fatal(err)
	}
	manifestAttestation, err := acquisitionmanifest.SealAcquisitionFileSelectionEvidenceAttestation(manifestPolicy, acquisitionmanifest.AcquisitionFileSelectionEvidenceAttestation{
		SubjectType:  acquisitionmanifest.AcquisitionFileSelectionClaimSubject,
		GameScopedID: 10, ClaimSHA256: verificationBlockadeValueSHA256(selection.Records[0]),
		ProducerSHA256: strings.Repeat("5", 64), ReviewerSHA256: strings.Repeat("6", 64),
		CompletedUnix: 800, ReviewedUnix: 900, ExpiresUnix: 1100, IndependentReview: true,
	})
	if err != nil {
		t.Fatal(err)
	}
	manifestTrust, err := acquisitionmanifest.BuildAcquisitionFileSelectionEvidenceTrustBinding(proposalBytes, selectionBytes, adaptiveManifest.Manifest, manifestEvaluationUnix, manifestPolicy, []acquisitionmanifest.AcquisitionFileSelectionEvidenceAttestation{manifestAttestation})
	if err != nil {
		t.Fatal(err)
	}
	resolution := nexusresolver.Result{
		SchemaVersion: nexusresolver.SchemaVersion, Provider: acquisitionmanifest.ProviderNexus,
		GameDomain: "skyrimspecialedition", AcquisitionManifestSHA256: verificationBlockadeBytesSHA256(manifestBytes),
		Entries: []nexusresolver.Entry{{
			CandidateID: candidateID, GameScopedID: 10, FileID: 1001,
			LinkCount: 1, LinkSetSHA256: strings.Repeat("B", 64),
		}},
		ProposalOnly: true, ProviderCallsMade: true, EphemeralLinksResolved: true,
	}
	resolutionBytes := verificationBlockadeJSON(t, resolution)
	linkPolicy, err := nexusresolver.SealNexusLinkResolutionEvidenceTrustPolicy(nexusresolver.NexusLinkResolutionEvidenceTrustPolicy{
		SchemaVersion:   nexusresolver.NexusLinkResolutionEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256: strings.Repeat("7", 64), TrustedProducerSHA256: []string{strings.Repeat("8", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("9", 64)}, MaximumTTLSeconds: 500,
	})
	if err != nil {
		t.Fatal(err)
	}
	claim := verificationBlockadeLinkClaim{
		SchemaVersion: resolution.SchemaVersion, Provider: resolution.Provider, GameDomain: resolution.GameDomain,
		AcquisitionManifestSHA256: resolution.AcquisitionManifestSHA256,
		ProposalOnly:              true, ProviderCallsMade: true, EphemeralLinksResolved: true, Entry: resolution.Entries[0],
	}
	linkAttestation, err := nexusresolver.SealNexusLinkResolutionEvidenceAttestation(linkPolicy, nexusresolver.NexusLinkResolutionEvidenceAttestation{
		SubjectType: nexusresolver.NexusLinkResolutionClaimSubject, CandidateID: candidateID,
		ClaimSHA256: verificationBlockadeValueSHA256(claim), ProducerSHA256: strings.Repeat("8", 64),
		ReviewerSHA256: strings.Repeat("9", 64), CompletedUnix: 1800, ReviewedUnix: 1900,
		ExpiresUnix: 2100, IndependentReview: true,
	})
	if err != nil {
		t.Fatal(err)
	}
	linkTrust, err := nexusresolver.BuildNexusLinkResolutionEvidenceTrustBinding(proposalBytes, selectionBytes, manifestBytes, resolutionBytes, manifestTrust, manifestEvaluationUnix, linkEvaluationUnix, linkPolicy, []nexusresolver.NexusLinkResolutionEvidenceAttestation{linkAttestation})
	if err != nil {
		t.Fatal(err)
	}
	return downloadplan.AdaptiveTrustedPlanInputs{
		Admission: admission, Envelope: envelope, AdaptiveEvidenceTrust: adaptiveTrust,
		HardwareProfile: profile, Catalog: catalog, AdaptiveRequest: request,
		AdaptiveEvidence: evidence, AdaptiveProposal: adaptiveProposal, AdaptiveManifest: adaptiveManifest,
		ManifestEvidenceTrust: manifestTrust, LinkResolutionEvidenceTrust: linkTrust,
		ManifestEvaluationUnix: manifestEvaluationUnix, LinkResolutionEvaluationUnix: linkEvaluationUnix,
		ProposalBytes: proposalBytes, SelectionBytes: selectionBytes,
		ManifestBytes: manifestBytes, LinkResolutionBytes: resolutionBytes,
	}
}

type verificationBlockadeLinkClaim struct {
	SchemaVersion             string              `json:"schema_version"`
	Provider                  string              `json:"provider"`
	GameDomain                string              `json:"game_domain"`
	AcquisitionManifestSHA256 string              `json:"acquisition_manifest_sha256"`
	ProposalOnly              bool                `json:"proposal_only"`
	ProviderCallsMade         bool                `json:"provider_calls_made"`
	EphemeralLinksResolved    bool                `json:"ephemeral_download_links_resolved"`
	DownloadURLsPersisted     bool                `json:"download_urls_persisted"`
	DownloadAuthorized        bool                `json:"mod_download_authorized"`
	FormalProfileWrite        bool                `json:"formal_profile_write_authorized"`
	ModActivation             bool                `json:"mod_activation_authorized"`
	LOOTApply                 bool                `json:"loot_apply_authorized"`
	LoadOrderApply            bool                `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation  bool                `json:"cloud_automatic_invocation"`
	Entry                     nexusresolver.Entry `json:"entry"`
}

func verificationBlockadeProfile() hardwareprofile.Profile {
	return hardwareprofile.Profile{
		SchemaVersion: hardwareprofile.SchemaVersion,
		Collector:     hardwareprofile.CollectorInfo{Platform: "windows", ReadOnly: true},
		OS:            hardwareprofile.OSInfo{Version: "10.0", BuildNumber: "26100"},
		CPU:           hardwareprofile.CPUInfo{Name: "Test CPU", PhysicalCores: 16, LogicalProcessors: 32},
		RAM:           hardwareprofile.RAMInfo{TotalBytes: 64 << 30},
		GPUs:          []hardwareprofile.GPUInfo{{Name: "Test GPU", VRAMBytes: 32 << 30, VRAMConfidence: "HIGH"}},
		Displays:      []hardwareprofile.DisplayInfo{{Width: 3840, Height: 2160, PixelCount: 3840 * 2160, ResolutionSeen: true}},
		Volumes:       []hardwareprofile.VolumeInfo{{DeviceID: "V:", SizeBytes: 2 << 40, FreeBytes: 1 << 40}},
		Envelope: hardwareprofile.PerformanceEnvelope{
			PrimaryGPUName: "Test GPU", PrimaryGPUVRAMBytes: 32 << 30, VRAMBudgetBytes: 24 << 30,
			VRAMConfidence: "HIGH", RAMWorkingSetBytes: 44 << 30, StorageStagingBytes: 800 << 30,
			LargestFreeVolume: "V:", CPUWorkerBudget: 30, DisplayPixelCount: 3840 * 2160,
			PlanningMode: "MAXIMIZE_WITH_HIGH_CONFIDENCE_VRAM", MaxPerformancePlanSafe: true,
		},
		Complete: true,
	}
}

func verificationBlockadeJSON(t *testing.T, value any) []byte {
	t.Helper()
	raw, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func verificationBlockadeValueSHA256(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func verificationBlockadeBytesSHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
