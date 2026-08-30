package downloadplan

import (
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/nexusresolver"
	"skyrimmodops/supervisor/internal/proposalpipeline"
)

func TestAdaptiveTrustedPlanRequiresValidatedUpstreamTrust(t *testing.T) {
	inputs := adaptiveTrustedPlanFixture(t)
	result, err := BuildAdaptiveTrustedPlan(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAdaptiveTrustedPlan(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.SchemaVersion != AdaptiveTrustedPlanSchemaVersion ||
		result.AdaptiveManifestBindingSHA256 != inputs.AdaptiveManifest.BindingSHA256 ||
		result.LinkResolutionTrustBindingSHA256 != inputs.LinkResolutionEvidenceTrust.BindingSHA256 ||
		result.DownloadPlanSHA256 == "" || result.BindingSHA256 == "" ||
		!result.DevelopmentOnly || !result.PlanOnly || !result.ReadOnly ||
		result.ProviderCallsAuthorized || result.DownloadAuthorized ||
		result.RuntimeActionAuthorized || result.RuntimeCaptureAuthorized ||
		result.RuntimeInputAuthorized || result.RuntimeLaunchAuthorized ||
		result.GameOrMO2AccessAuthorized || result.FilesystemMutationAuthorized ||
		result.ConfigOrDriverWriteAuthorized || result.InstallationAuthorized ||
		result.ModActivationAuthorized || result.AutomaticModDeletionAuthorized ||
		result.LOOTApplyAuthorized || result.LoadOrderApplyAuthorized ||
		result.FormalProfileWriteAuthorized || result.CapacityConsumptionAuthorized ||
		result.Event182Authorized || result.ProductionMergeAuthorized ||
		result.PublicReleaseAuthorized || result.SourcePromotionAuthorized ||
		result.Plan.ProviderCallsMade || result.Plan.DownloadAuthorized ||
		result.Plan.FilesystemWritesAuthorized {
		t.Fatalf("trusted plan widened authority or drifted identity: %#v", result)
	}

	inputs.AdaptiveManifest = acquisitionmanifest.AdaptiveTrustedManifest{}
	if _, err := BuildAdaptiveTrustedPlan(inputs); err == nil {
		t.Fatal("plain manifest admitted without adaptive trust")
	}
}

func TestAdaptiveTrustedPlanRejectsAmbiguousManifestJSON(t *testing.T) {
	inputs := adaptiveTrustedPlanFixture(t)
	inputs.ManifestBytes = []byte(strings.Replace(string(inputs.ManifestBytes), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1))
	if _, err := BuildAdaptiveTrustedPlan(inputs); err == nil || !strings.Contains(err.Error(), "ambiguity") {
		t.Fatalf("ambiguous manifest error = %v", err)
	}
}

func TestAdaptiveTrustedPlanRejectsLinkTrustDrift(t *testing.T) {
	inputs := adaptiveTrustedPlanFixture(t)
	inputs.LinkResolutionEvidenceTrust.DownloadAuthorized = true
	if _, err := BuildAdaptiveTrustedPlan(inputs); err == nil {
		t.Fatal("authority-widened link-resolution trust admitted")
	}
}

func TestAdaptiveTrustedPlanRejectsOutputAuthorityDrift(t *testing.T) {
	inputs := adaptiveTrustedPlanFixture(t)
	result, err := BuildAdaptiveTrustedPlan(inputs)
	if err != nil {
		t.Fatal(err)
	}
	result.Event182Authorized = true
	if err := ValidateAdaptiveTrustedPlan(result, inputs); err == nil {
		t.Fatal("Event182-widened trusted plan validated")
	}
}

func adaptiveTrustedPlanFixture(t *testing.T) AdaptiveTrustedPlanInputs {
	t.Helper()
	const manifestEvaluationUnix int64 = 1000
	const linkEvaluationUnix int64 = 2000
	candidateID := "nexus:skyrimspecialedition:10"
	profile := adaptiveTrustedPlanProfile()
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
		{modlistplanner.AdaptiveAdmissionClaimSubject, adaptiveTrustedPlanValueSHA256(evidence[0])},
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
	proposalBytes := adaptiveTrustedPlanJSON(t, legacyProposal)
	selection := acquisitionmanifest.SelectionSet{
		SchemaVersion: acquisitionmanifest.SelectionSchemaVersion,
		GameDomain:    "skyrimspecialedition",
		Records: []acquisitionmanifest.SelectionRecord{{
			GameScopedID: 10, FileID: 1001, FileName: "candidate.7z", Version: "1.0", ReviewComplete: true,
		}},
	}
	selectionBytes := adaptiveTrustedPlanJSON(t, selection)
	adaptiveManifest, err := acquisitionmanifest.BuildAdaptiveTrustedManifest(admission, envelope, adaptiveTrust, profile, catalog, request, evidence, adaptiveProposal, manifestEvaluationUnix, proposalBytes, selectionBytes)
	if err != nil {
		t.Fatal(err)
	}
	manifestBytes := adaptiveTrustedPlanJSON(t, adaptiveManifest.Manifest)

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
		GameScopedID: 10, ClaimSHA256: adaptiveTrustedPlanValueSHA256(selection.Records[0]),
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
		GameDomain: "skyrimspecialedition", AcquisitionManifestSHA256: adaptiveTrustedPlanBytesSHA256(manifestBytes),
		Entries:      []nexusresolver.Entry{{CandidateID: candidateID, GameScopedID: 10, FileID: 1001, LinkCount: 1, LinkSetSHA256: strings.Repeat("B", 64)}},
		ProposalOnly: true, ProviderCallsMade: true, EphemeralLinksResolved: true,
	}
	resolutionBytes := adaptiveTrustedPlanJSON(t, resolution)
	linkPolicy, err := nexusresolver.SealNexusLinkResolutionEvidenceTrustPolicy(nexusresolver.NexusLinkResolutionEvidenceTrustPolicy{
		SchemaVersion:   nexusresolver.NexusLinkResolutionEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256: strings.Repeat("7", 64), TrustedProducerSHA256: []string{strings.Repeat("8", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("9", 64)}, MaximumTTLSeconds: 500,
	})
	if err != nil {
		t.Fatal(err)
	}
	claim := adaptiveTrustedPlanLinkClaim{
		SchemaVersion: resolution.SchemaVersion, Provider: resolution.Provider, GameDomain: resolution.GameDomain,
		AcquisitionManifestSHA256: resolution.AcquisitionManifestSHA256,
		ProposalOnly:              true, ProviderCallsMade: true, EphemeralLinksResolved: true, Entry: resolution.Entries[0],
	}
	linkAttestation, err := nexusresolver.SealNexusLinkResolutionEvidenceAttestation(linkPolicy, nexusresolver.NexusLinkResolutionEvidenceAttestation{
		SubjectType: nexusresolver.NexusLinkResolutionClaimSubject, CandidateID: candidateID,
		ClaimSHA256: adaptiveTrustedPlanValueSHA256(claim), ProducerSHA256: strings.Repeat("8", 64),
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
	return AdaptiveTrustedPlanInputs{
		Admission: admission, Envelope: envelope, AdaptiveEvidenceTrust: adaptiveTrust,
		HardwareProfile: profile, Catalog: catalog, AdaptiveRequest: request,
		AdaptiveEvidence: evidence, AdaptiveProposal: adaptiveProposal, AdaptiveManifest: adaptiveManifest,
		ManifestEvidenceTrust: manifestTrust, LinkResolutionEvidenceTrust: linkTrust,
		ManifestEvaluationUnix: manifestEvaluationUnix, LinkResolutionEvaluationUnix: linkEvaluationUnix,
		ProposalBytes: proposalBytes, SelectionBytes: selectionBytes,
		ManifestBytes: manifestBytes, LinkResolutionBytes: resolutionBytes,
	}
}

type adaptiveTrustedPlanLinkClaim struct {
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

func adaptiveTrustedPlanProfile() hardwareprofile.Profile {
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

func adaptiveTrustedPlanJSON(t *testing.T, value any) []byte {
	t.Helper()
	raw, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}
