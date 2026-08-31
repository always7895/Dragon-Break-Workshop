package staticlayout

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/contentdisposition"
	"skyrimmodops/supervisor/internal/downloadplan"
	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/nexusresolver"
	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/proposalpipeline"
	"skyrimmodops/supervisor/internal/quarantinedownload"
	"skyrimmodops/supervisor/internal/quarantineextract"
	"skyrimmodops/supervisor/internal/quarantineverify"
	"skyrimmodops/supervisor/internal/stagedcontent"
	"skyrimmodops/supervisor/internal/stagingverify"
)

func TestSelectionTrustedStaticLayoutBlockadeRequiresExactAdmissionBlockadeAndDeniesAuthority(t *testing.T) {
	inputs := staticLayoutBlockadeFixture(t)
	result, err := BuildSelectionTrustedStaticLayoutBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedStaticLayoutBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.PayloadAdmissionBlockadeBindingSHA256 != inputs.AdmissionBlockade.BindingSHA256 ||
		result.StagedContentInventoryBindingSHA256 != inputs.AdmissionBlockade.StagedContentInventoryBindingSHA256 ||
		result.StagingVerificationBindingSHA256 != inputs.AdmissionBlockade.StagingVerificationBindingSHA256 ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedStaticLayoutBlockadeReason ||
		result.BindingSHA256 == "" || selectionTrustedStaticLayoutAuthorityOpen(result) {
		t.Fatalf("payload admission blockade drifted: %#v", result)
	}
}

func TestSelectionTrustedStaticLayoutBlockadeRejectsMissingDriftedOrOpenAdmissionBlockade(t *testing.T) {
	for name, mutate := range map[string]func(*SelectionTrustedStaticLayoutBlockadeInputs){
		"missing": func(x *SelectionTrustedStaticLayoutBlockadeInputs) {
			x.AdmissionBlockade = payloadadmission.SelectionTrustedPayloadAdmissionBlockade{}
		},
		"identity": func(x *SelectionTrustedStaticLayoutBlockadeInputs) {
			x.AdmissionBlockade.BindingSHA256 = strings.Repeat("F", 64)
		},
		"authority": func(x *SelectionTrustedStaticLayoutBlockadeInputs) {
			x.AdmissionBlockade.ContentDispositionAuthorized = true
		},
	} {
		inputs := staticLayoutBlockadeFixture(t)
		mutate(&inputs)
		if _, err := BuildSelectionTrustedStaticLayoutBlockade(inputs); err == nil {
			t.Fatalf("%s admitted", name)
		}
	}
}

func TestSelectionTrustedStaticLayoutBlockadeRejectsReplayedDispositionInputs(t *testing.T) {
	inputs := staticLayoutBlockadeFixture(t)
	p := &inputs.AdmissionBlockadeInputs.DispositionBlockadeInputs.InventoryBlockadeInputs.VerificationBlockadeInputs.ExtractionBlockadeInputs.VerificationBlockadeInputs.DownloadBlockadeInputs.PlanBytes
	*p = append([]byte(nil), (*p)...)
	(*p)[0] = ' '
	if _, err := BuildSelectionTrustedStaticLayoutBlockade(inputs); err == nil {
		t.Fatal("replayed inputs admitted")
	}
}

func TestSelectionTrustedStaticLayoutBlockadeRejectsLayoutAdmissionReviewMappingOverlapOrFilesystemAuthority(t *testing.T) {
	inputs := staticLayoutBlockadeFixture(t)
	result, err := BuildSelectionTrustedStaticLayoutBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	for name, mutate := range map[string]func(*SelectionTrustedStaticLayoutBlockade){
		"static layout":   func(x *SelectionTrustedStaticLayoutBlockade) { x.StaticLayoutManifestAuthorized = true },
		"admission bytes": func(x *SelectionTrustedStaticLayoutBlockade) { x.PayloadAdmissionDocumentIngestionAuthorized = true },
		"review bytes":    func(x *SelectionTrustedStaticLayoutBlockade) { x.LayoutReviewDocumentIngestionAuthorized = true },
		"target mapping":  func(x *SelectionTrustedStaticLayoutBlockade) { x.TargetPathMappingAuthorized = true },
		"overlap":         func(x *SelectionTrustedStaticLayoutBlockade) { x.OverlapClassificationAuthorized = true },
		"filesystem":      func(x *SelectionTrustedStaticLayoutBlockade) { x.FilesystemReadsAuthorized = true },
	} {
		candidate := result
		mutate(&candidate)
		if ValidateSelectionTrustedStaticLayoutBlockade(candidate, inputs) == nil {
			t.Fatalf("%s authority admitted", name)
		}
	}
}

func TestSelectionTrustedStaticLayoutBlockadePreservesHistoricalBuildWithoutInvocation(t *testing.T) {
	var historical func([]byte, []byte) (Result, error) = Build
	if historical == nil {
		t.Fatal("historical Build disappeared")
	}
}

func staticLayoutBlockadeFixture(t *testing.T) SelectionTrustedStaticLayoutBlockadeInputs {
	t.Helper()
	upstreamInputs := staticLayoutPayloadAdmissionBlockadeFixture(t)
	upstream, err := payloadadmission.BuildSelectionTrustedPayloadAdmissionBlockade(upstreamInputs)
	if err != nil {
		t.Fatal(err)
	}
	return SelectionTrustedStaticLayoutBlockadeInputs{AdmissionBlockade: upstream, AdmissionBlockadeInputs: upstreamInputs}
}

func staticLayoutPayloadAdmissionBlockadeFixture(t *testing.T) payloadadmission.SelectionTrustedPayloadAdmissionBlockadeInputs {
	t.Helper()
	upstreamInputs := staticLayoutContentDispositionBlockadeFixture(t)
	upstream, err := contentdisposition.BuildSelectionTrustedContentDispositionBlockade(upstreamInputs)
	if err != nil {
		t.Fatal(err)
	}
	return payloadadmission.SelectionTrustedPayloadAdmissionBlockadeInputs{DispositionBlockade: upstream, DispositionBlockadeInputs: upstreamInputs}
}
func staticLayoutContentDispositionBlockadeFixture(t *testing.T) contentdisposition.SelectionTrustedContentDispositionBlockadeInputs {
	t.Helper()
	upstreamInputs := staticLayoutStagedContentInventoryBlockadeFixture(t)
	upstream, err := stagedcontent.BuildSelectionTrustedStagedContentInventoryBlockade(upstreamInputs)
	if err != nil {
		t.Fatal(err)
	}
	return contentdisposition.SelectionTrustedContentDispositionBlockadeInputs{InventoryBlockade: upstream, InventoryBlockadeInputs: upstreamInputs}
}

func staticLayoutStagedContentInventoryBlockadeFixture(t *testing.T) stagedcontent.SelectionTrustedStagedContentInventoryBlockadeInputs {
	t.Helper()
	extractionInputs := staticLayoutStagingExtractionBlockadeFixture(t)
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
	return stagedcontent.SelectionTrustedStagedContentInventoryBlockadeInputs{
		VerificationBlockade:       verificationBlockade,
		VerificationBlockadeInputs: verificationInputs,
	}
}

func staticLayoutStagingExtractionBlockadeFixture(t *testing.T) quarantineextract.SelectionTrustedExtractionBlockadeInputs {
	t.Helper()
	verificationInputs := staticLayoutExtractionVerificationBlockadeFixture(t)
	verificationBlockade, err := quarantineverify.BuildSelectionTrustedVerificationBlockade(verificationInputs)
	if err != nil {
		t.Fatal(err)
	}
	return quarantineextract.SelectionTrustedExtractionBlockadeInputs{
		VerificationBlockade:       verificationBlockade,
		VerificationBlockadeInputs: verificationInputs,
	}
}

func staticLayoutExtractionVerificationBlockadeFixture(t *testing.T) quarantineverify.SelectionTrustedVerificationBlockadeInputs {
	t.Helper()
	baseInputs := staticLayoutAdaptiveTrustedPlanFixture(t)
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
		PlanBytes:         staticLayoutBlockadeJSON(t, trustedPlan.Plan.Plan),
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

func staticLayoutAdaptiveTrustedPlanFixture(t *testing.T) downloadplan.AdaptiveTrustedPlanInputs {
	t.Helper()
	const manifestEvaluationUnix int64 = 1000
	const linkEvaluationUnix int64 = 2000
	candidateID := "nexus:skyrimspecialedition:10"
	profile := staticLayoutBlockadeProfile()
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
		{modlistplanner.AdaptiveAdmissionClaimSubject, staticLayoutBlockadeValueSHA256(evidence[0])},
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
	proposalBytes := staticLayoutBlockadeJSON(t, legacyProposal)
	selection := acquisitionmanifest.SelectionSet{
		SchemaVersion: acquisitionmanifest.SelectionSchemaVersion,
		GameDomain:    "skyrimspecialedition",
		Records: []acquisitionmanifest.SelectionRecord{{
			GameScopedID: 10, FileID: 1001, FileName: "candidate.7z", Version: "1.0", ReviewComplete: true,
		}},
	}
	selectionBytes := staticLayoutBlockadeJSON(t, selection)
	adaptiveManifest, err := acquisitionmanifest.BuildAdaptiveTrustedManifest(admission, envelope, adaptiveTrust, profile, catalog, request, evidence, adaptiveProposal, manifestEvaluationUnix, proposalBytes, selectionBytes)
	if err != nil {
		t.Fatal(err)
	}
	manifestBytes := staticLayoutBlockadeJSON(t, adaptiveManifest.Manifest)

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
		GameScopedID: 10, ClaimSHA256: staticLayoutBlockadeValueSHA256(selection.Records[0]),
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
		GameDomain: "skyrimspecialedition", AcquisitionManifestSHA256: staticLayoutBlockadeBytesSHA256(manifestBytes),
		Entries: []nexusresolver.Entry{{
			CandidateID: candidateID, GameScopedID: 10, FileID: 1001,
			LinkCount: 1, LinkSetSHA256: strings.Repeat("B", 64),
		}},
		ProposalOnly: true, ProviderCallsMade: true, EphemeralLinksResolved: true,
	}
	resolutionBytes := staticLayoutBlockadeJSON(t, resolution)
	linkPolicy, err := nexusresolver.SealNexusLinkResolutionEvidenceTrustPolicy(nexusresolver.NexusLinkResolutionEvidenceTrustPolicy{
		SchemaVersion:   nexusresolver.NexusLinkResolutionEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256: strings.Repeat("7", 64), TrustedProducerSHA256: []string{strings.Repeat("8", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("9", 64)}, MaximumTTLSeconds: 500,
	})
	if err != nil {
		t.Fatal(err)
	}
	claim := staticLayoutBlockadeLinkClaim{
		SchemaVersion: resolution.SchemaVersion, Provider: resolution.Provider, GameDomain: resolution.GameDomain,
		AcquisitionManifestSHA256: resolution.AcquisitionManifestSHA256,
		ProposalOnly:              true, ProviderCallsMade: true, EphemeralLinksResolved: true, Entry: resolution.Entries[0],
	}
	linkAttestation, err := nexusresolver.SealNexusLinkResolutionEvidenceAttestation(linkPolicy, nexusresolver.NexusLinkResolutionEvidenceAttestation{
		SubjectType: nexusresolver.NexusLinkResolutionClaimSubject, CandidateID: candidateID,
		ClaimSHA256: staticLayoutBlockadeValueSHA256(claim), ProducerSHA256: strings.Repeat("8", 64),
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

type staticLayoutBlockadeLinkClaim struct {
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

func staticLayoutBlockadeProfile() hardwareprofile.Profile {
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

func staticLayoutBlockadeJSON(t *testing.T, value any) []byte {
	t.Helper()
	raw, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func staticLayoutBlockadeValueSHA256(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func staticLayoutBlockadeBytesSHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
