package acquisitionmanifest

import (
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/proposalpipeline"
)

const adaptiveTrustedManifestEvaluationUnix int64 = 1000

type adaptiveTrustedManifestFixture struct {
	profile        hardwareprofile.Profile
	catalog        modlistplanner.Catalog
	request        modlistplanner.AdaptiveRequest
	evidence       []modlistplanner.AdaptiveEvidence
	proposal       modlistplanner.AdaptiveProposal
	binding        modlistplanner.AdaptiveAdmissionEvidenceTrustBinding
	envelope       modlistplanner.AdaptiveTrustedProposalEnvelope
	admission      proposalpipeline.AdaptiveTrustedAdmission
	proposalBytes  []byte
	selectionBytes []byte
}

func TestAdaptiveTrustedManifestRequiresValidatedAdmission(t *testing.T) {
	fixture := newAdaptiveTrustedManifestFixture(t)
	if _, err := BuildAdaptiveTrustedManifest(proposalpipeline.AdaptiveTrustedAdmission{}, fixture.envelope, fixture.binding, fixture.profile, fixture.catalog, fixture.request, fixture.evidence, fixture.proposal, adaptiveTrustedManifestEvaluationUnix, fixture.proposalBytes, fixture.selectionBytes); err == nil {
		t.Fatal("plain acquisition inputs admitted without adaptive trusted admission")
	}
	result, err := BuildAdaptiveTrustedManifest(fixture.admission, fixture.envelope, fixture.binding, fixture.profile, fixture.catalog, fixture.request, fixture.evidence, fixture.proposal, adaptiveTrustedManifestEvaluationUnix, fixture.proposalBytes, fixture.selectionBytes)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAdaptiveTrustedManifest(result, fixture.admission, fixture.envelope, fixture.binding, fixture.profile, fixture.catalog, fixture.request, fixture.evidence, fixture.proposal, adaptiveTrustedManifestEvaluationUnix, fixture.proposalBytes, fixture.selectionBytes); err != nil {
		t.Fatal(err)
	}
	if result.SchemaVersion != AdaptiveTrustedManifestSchemaVersion || result.AdmissionSHA256 != fixture.admission.AdmissionSHA256 ||
		result.AdaptiveProposalSHA256 != fixture.proposal.ProposalSHA256 || result.BindingSHA256 == "" ||
		!result.DevelopmentOnly || !result.ProposalOnly || !result.ReadOnly ||
		result.ProviderCallsAuthorized || result.DownloadAuthorized || result.RuntimeActionAuthorized ||
		result.RuntimeCaptureAuthorized || result.RuntimeInputAuthorized || result.RuntimeLaunchAuthorized ||
		result.GameOrMO2AccessAuthorized || result.FilesystemMutationAuthorized || result.ConfigOrDriverWriteAuthorized ||
		result.InstallationAuthorized || result.ModActivationAuthorized || result.AutomaticModDeletionAuthorized ||
		result.LOOTApplyAuthorized || result.LoadOrderApplyAuthorized || result.FormalProfileWriteAuthorized ||
		result.CapacityConsumptionAuthorized || result.Event182Authorized || result.ProductionMergeAuthorized ||
		result.PublicReleaseAuthorized || result.SourcePromotionAuthorized || result.Manifest.ProviderCallsMade ||
		result.Manifest.DownloadAuthorized {
		t.Fatalf("adaptive trusted manifest widened authority or drifted identity: %#v", result)
	}
}

func TestAdaptiveTrustedManifestRejectsLegacySelectionDrift(t *testing.T) {
	fixture := newAdaptiveTrustedManifestFixture(t)
	legacy := proposalFixture()
	legacy.Proposal.Selected = legacy.Proposal.Selected[:1]
	_, err := BuildAdaptiveTrustedManifest(fixture.admission, fixture.envelope, fixture.binding, fixture.profile, fixture.catalog, fixture.request, fixture.evidence, fixture.proposal, adaptiveTrustedManifestEvaluationUnix, mustJSON(t, legacy), fixture.selectionBytes)
	if err == nil || !strings.Contains(err.Error(), "selections drifted") {
		t.Fatalf("legacy/adaptive selection drift error = %v", err)
	}
}

func TestAdaptiveTrustedManifestRejectsAmbiguousJSON(t *testing.T) {
	fixture := newAdaptiveTrustedManifestFixture(t)
	ambiguous := []byte(strings.Replace(string(fixture.selectionBytes), `"review_complete":true`, `"review_complete":false,"review_complete":true`, 1))
	_, err := BuildAdaptiveTrustedManifest(fixture.admission, fixture.envelope, fixture.binding, fixture.profile, fixture.catalog, fixture.request, fixture.evidence, fixture.proposal, adaptiveTrustedManifestEvaluationUnix, fixture.proposalBytes, ambiguous)
	if err == nil || !strings.Contains(err.Error(), "ambiguity") {
		t.Fatalf("ambiguous selection error = %v", err)
	}
}

func TestAdaptiveTrustedManifestRejectsAuthorityDrift(t *testing.T) {
	fixture := newAdaptiveTrustedManifestFixture(t)
	result, err := BuildAdaptiveTrustedManifest(fixture.admission, fixture.envelope, fixture.binding, fixture.profile, fixture.catalog, fixture.request, fixture.evidence, fixture.proposal, adaptiveTrustedManifestEvaluationUnix, fixture.proposalBytes, fixture.selectionBytes)
	if err != nil {
		t.Fatal(err)
	}
	result.Event182Authorized = true
	if err := ValidateAdaptiveTrustedManifest(result, fixture.admission, fixture.envelope, fixture.binding, fixture.profile, fixture.catalog, fixture.request, fixture.evidence, fixture.proposal, adaptiveTrustedManifestEvaluationUnix, fixture.proposalBytes, fixture.selectionBytes); err == nil {
		t.Fatal("authority-widened adaptive trusted manifest validated")
	}
}

func newAdaptiveTrustedManifestFixture(t *testing.T) adaptiveTrustedManifestFixture {
	t.Helper()
	profile := adaptiveTrustedManifestProfile()
	catalog := modlistplanner.Catalog{SchemaVersion: modlistplanner.CatalogSchemaVersion}
	evidence := make([]modlistplanner.AdaptiveEvidence, 0, 2)
	for index, gameScopedID := range []int{10, 20} {
		id := fmt.Sprintf("nexus:skyrimspecialedition:%d", gameScopedID)
		catalog.Candidates = append(catalog.Candidates, modlistplanner.Candidate{ID: id, Name: id, QualityScore: 1000 - index, VRAMBytes: 1, RAMBytes: 1, InstallBytes: 1, CPULoadWeight: 1, PluginClass: modlistplanner.PluginNone, PlayerVisibleText: true, ZHTWReady: true})
		evidence = append(evidence, modlistplanner.AdaptiveEvidence{CandidateID: id, FeatureKeys: []string{fmt.Sprintf("feature-%d", index)}, MaintenanceState: "maintained", MaintenanceScore: 900, MaintenanceEvidenceSHA256: strings.Repeat("A", 64), MaintenanceEvidenceCurrent: true, DependencyClosureComplete: true, ConflictClosureComplete: true, PatchClosureComplete: true, ReviewedHandlingComplete: true, RuntimeCompatibilityComplete: true, NativeABICompatibilityComplete: true, GeneratorOutputsComplete: true, MCMSettingsPlanComplete: true, RequiredLocalizationResourcesComplete: true, SaveCompatibilityAdmissible: true})
	}
	request := modlistplanner.AdaptiveRequest{SchemaVersion: modlistplanner.AdaptiveRequestSchemaVersion, PlanMode: modlistplanner.AdaptivePlanModeCapacityProbe, RequestedCeiling: 2, FullPluginBudget: 254, LightPluginBudget: 4096}
	proposal, err := modlistplanner.PlanAdaptive(profile, catalog, request, evidence)
	if err != nil {
		t.Fatal(err)
	}
	policy, err := modlistplanner.SealAdaptiveAdmissionEvidenceTrustPolicy(modlistplanner.AdaptiveAdmissionEvidenceTrustPolicy{SchemaVersion: modlistplanner.AdaptiveAdmissionEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("3", 64)}, MaximumTTLSeconds: 500})
	if err != nil {
		t.Fatal(err)
	}
	sort.Slice(evidence, func(i, j int) bool { return evidence[i].CandidateID < evidence[j].CandidateID })
	attestations := make([]modlistplanner.AdaptiveAdmissionEvidenceAttestation, 0, len(evidence)*2)
	for _, item := range evidence {
		for _, subject := range []struct{ subjectType, claim string }{{modlistplanner.AdaptiveAdmissionClaimSubject, adaptiveTrustedManifestHash(item)}, {modlistplanner.AdaptiveMaintenanceEvidenceSubject, item.MaintenanceEvidenceSHA256}} {
			sealed, err := modlistplanner.SealAdaptiveAdmissionEvidenceAttestation(policy, modlistplanner.AdaptiveAdmissionEvidenceAttestation{SubjectType: subject.subjectType, CandidateID: item.CandidateID, ClaimSHA256: subject.claim, ProducerSHA256: strings.Repeat("2", 64), ReviewerSHA256: strings.Repeat("3", 64), CompletedUnix: 900, ReviewedUnix: 950, ExpiresUnix: 1100, IndependentReview: true})
			if err != nil {
				t.Fatal(err)
			}
			attestations = append(attestations, sealed)
		}
	}
	binding, err := modlistplanner.BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveTrustedManifestEvaluationUnix, policy, attestations)
	if err != nil {
		t.Fatal(err)
	}
	envelope, err := modlistplanner.BuildAdaptiveTrustedProposalEnvelope(binding, profile, catalog, request, evidence, proposal, adaptiveTrustedManifestEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	admission, err := proposalpipeline.BuildAdaptiveTrustedAdmission(envelope, binding, profile, catalog, request, evidence, proposal, adaptiveTrustedManifestEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	selectionBytes := mustJSON(t, SelectionSet{SchemaVersion: SelectionSchemaVersion, GameDomain: "skyrimspecialedition", Records: []SelectionRecord{{GameScopedID: 20, FileID: 2002, FileName: "second.7z", Version: "2.0", ReviewComplete: true}, {GameScopedID: 10, FileID: 1001, FileName: "first.7z", Version: "1.0", ReviewComplete: true}}})
	return adaptiveTrustedManifestFixture{profile: profile, catalog: catalog, request: request, evidence: evidence, proposal: proposal, binding: binding, envelope: envelope, admission: admission, proposalBytes: mustJSON(t, proposalFixture()), selectionBytes: selectionBytes}
}

func adaptiveTrustedManifestProfile() hardwareprofile.Profile {
	return hardwareprofile.Profile{
		SchemaVersion: hardwareprofile.SchemaVersion,
		Collector:     hardwareprofile.CollectorInfo{Platform: "windows", ReadOnly: true},
		OS:            hardwareprofile.OSInfo{Version: "10.0", BuildNumber: "26100"},
		CPU:           hardwareprofile.CPUInfo{Name: "Test CPU", PhysicalCores: 16, LogicalProcessors: 32},
		RAM:           hardwareprofile.RAMInfo{TotalBytes: 64 << 30},
		GPUs:          []hardwareprofile.GPUInfo{{Name: "Test GPU", VRAMBytes: 32 << 30, VRAMConfidence: "HIGH"}},
		Displays:      []hardwareprofile.DisplayInfo{{Width: 3840, Height: 2160, PixelCount: 3840 * 2160, ResolutionSeen: true}},
		Volumes:       []hardwareprofile.VolumeInfo{{DeviceID: "V:", SizeBytes: 2 << 40, FreeBytes: 1 << 40}},
		Envelope:      hardwareprofile.PerformanceEnvelope{PrimaryGPUName: "Test GPU", PrimaryGPUVRAMBytes: 32 << 30, VRAMBudgetBytes: 24 << 30, VRAMConfidence: "HIGH", RAMWorkingSetBytes: 44 << 30, StorageStagingBytes: 800 << 30, LargestFreeVolume: "V:", CPUWorkerBudget: 30, DisplayPixelCount: 3840 * 2160, PlanningMode: "MAXIMIZE_WITH_HIGH_CONFIDENCE_VRAM", MaxPerformancePlanSafe: true},
		Complete:      true,
	}
}

func adaptiveTrustedManifestHash(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	return sha256Upper(raw)
}
