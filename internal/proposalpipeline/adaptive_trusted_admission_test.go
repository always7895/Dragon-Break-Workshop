package proposalpipeline

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
)

const adaptiveTrustedAdmissionEvaluationUnix int64 = 1000

func TestAdaptiveTrustedAdmissionRequiresValidatedEnvelope(t *testing.T) {
	profile, catalog, request, evidence, proposal, binding, envelope := adaptiveTrustedAdmissionFixture(t)
	if _, err := BuildAdaptiveTrustedAdmission(modlistplanner.AdaptiveTrustedProposalEnvelope{}, binding, profile, catalog, request, evidence, proposal, adaptiveTrustedAdmissionEvaluationUnix); err == nil {
		t.Fatal("plain adaptive proposal admitted without its trusted envelope")
	}
	admission, err := BuildAdaptiveTrustedAdmission(envelope, binding, profile, catalog, request, evidence, proposal, adaptiveTrustedAdmissionEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAdaptiveTrustedAdmission(admission, envelope, binding, profile, catalog, request, evidence, proposal, adaptiveTrustedAdmissionEvaluationUnix); err != nil {
		t.Fatal(err)
	}
	if !admission.DevelopmentOnly || !admission.ProposalOnly || !admission.ReadOnly || admission.AdmissionSHA256 == "" ||
		admission.ProviderCallsAuthorized || admission.DownloadAuthorized || admission.RuntimeActionAuthorized ||
		admission.RuntimeCaptureAuthorized || admission.RuntimeInputAuthorized || admission.RuntimeLaunchAuthorized ||
		admission.GameOrMO2AccessAuthorized || admission.FilesystemMutationAuthorized || admission.ConfigOrDriverWriteAuthorized ||
		admission.InstallationAuthorized || admission.ModActivationAuthorized || admission.AutomaticModDeletionAuthorized ||
		admission.LOOTApplyAuthorized || admission.LoadOrderApplyAuthorized || admission.FormalProfileWriteAuthorized ||
		admission.CapacityConsumptionAuthorized || admission.Event182Authorized || admission.ProductionMergeAuthorized ||
		admission.PublicReleaseAuthorized || admission.SourcePromotionAuthorized {
		t.Fatalf("adaptive admission widened authority: %#v", admission)
	}
}

func TestAdaptiveTrustedAdmissionRejectsUpstreamIdentityDrift(t *testing.T) {
	profile, catalog, request, evidence, proposal, binding, envelope := adaptiveTrustedAdmissionFixture(t)
	evidence[0].MaintenanceEvidenceSHA256 = strings.Repeat("9", 64)
	changed, err := modlistplanner.PlanAdaptive(profile, catalog, request, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if changed.ProposalSHA256 == proposal.ProposalSHA256 {
		t.Fatal("fixture mutation did not change proposal identity")
	}
	if _, err := BuildAdaptiveTrustedAdmission(envelope, binding, profile, catalog, request, evidence, changed, adaptiveTrustedAdmissionEvaluationUnix); err == nil {
		t.Fatal("original trusted envelope admitted changed caller evidence")
	}
}

func TestAdaptiveTrustedAdmissionRejectsAuthorityDrift(t *testing.T) {
	profile, catalog, request, evidence, proposal, binding, envelope := adaptiveTrustedAdmissionFixture(t)
	admission, err := BuildAdaptiveTrustedAdmission(envelope, binding, profile, catalog, request, evidence, proposal, adaptiveTrustedAdmissionEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	admission.Event182Authorized = true
	if err := ValidateAdaptiveTrustedAdmission(admission, envelope, binding, profile, catalog, request, evidence, proposal, adaptiveTrustedAdmissionEvaluationUnix); err == nil {
		t.Fatal("authority-widened adaptive admission validated")
	}
}

func adaptiveTrustedAdmissionFixture(t *testing.T) (hardwareprofile.Profile, modlistplanner.Catalog, modlistplanner.AdaptiveRequest, []modlistplanner.AdaptiveEvidence, modlistplanner.AdaptiveProposal, modlistplanner.AdaptiveAdmissionEvidenceTrustBinding, modlistplanner.AdaptiveTrustedProposalEnvelope) {
	t.Helper()
	profile := validProfile()
	catalog := modlistplanner.Catalog{SchemaVersion: modlistplanner.CatalogSchemaVersion}
	evidence := make([]modlistplanner.AdaptiveEvidence, 0, 2)
	for index := 0; index < 2; index++ {
		id := fmt.Sprintf("adaptive-%d", index)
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
		for _, subject := range []struct{ subjectType, claim string }{{modlistplanner.AdaptiveAdmissionClaimSubject, adaptiveTrustedAdmissionHash(item)}, {modlistplanner.AdaptiveMaintenanceEvidenceSubject, item.MaintenanceEvidenceSHA256}} {
			sealed, err := modlistplanner.SealAdaptiveAdmissionEvidenceAttestation(policy, modlistplanner.AdaptiveAdmissionEvidenceAttestation{SubjectType: subject.subjectType, CandidateID: item.CandidateID, ClaimSHA256: subject.claim, ProducerSHA256: strings.Repeat("2", 64), ReviewerSHA256: strings.Repeat("3", 64), CompletedUnix: 900, ReviewedUnix: 950, ExpiresUnix: 1100, IndependentReview: true})
			if err != nil {
				t.Fatal(err)
			}
			attestations = append(attestations, sealed)
		}
	}
	binding, err := modlistplanner.BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveTrustedAdmissionEvaluationUnix, policy, attestations)
	if err != nil {
		t.Fatal(err)
	}
	envelope, err := modlistplanner.BuildAdaptiveTrustedProposalEnvelope(binding, profile, catalog, request, evidence, proposal, adaptiveTrustedAdmissionEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	return profile, catalog, request, evidence, proposal, binding, envelope
}

func adaptiveTrustedAdmissionHash(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
