package downloadplan

import (
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
)

func TestAdaptiveSelectionTrustedPlanBindsSelectionTrustedManifest(t *testing.T) {
	inputs := adaptiveSelectionTrustedPlanFixture(t)
	result, err := BuildAdaptiveSelectionTrustedPlan(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAdaptiveSelectionTrustedPlan(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.SchemaVersion != AdaptiveSelectionTrustedPlanSchemaVersion ||
		result.AdaptiveTrustedPlanBindingSHA256 != inputs.Plan.BindingSHA256 ||
		result.SelectionTrustedManifestBindingSHA256 != inputs.SelectionTrustedManifest.BindingSHA256 ||
		result.FileSelectionEvidenceTrustBindingSHA256 != inputs.PlanInputs.ManifestEvidenceTrust.BindingSHA256 ||
		result.DownloadPlanSHA256 != inputs.Plan.DownloadPlanSHA256 || result.BindingSHA256 == "" ||
		!result.DevelopmentOnly || !result.PlanOnly || !result.ReadOnly ||
		adaptiveSelectionTrustedPlanAuthorityOpen(result) {
		t.Fatalf("selection-trusted plan widened authority or drifted identity: %#v", result)
	}
}

func TestAdaptiveSelectionTrustedPlanRejectsMissingSelectionTrustedManifest(t *testing.T) {
	inputs := adaptiveSelectionTrustedPlanFixture(t)
	inputs.SelectionTrustedManifest = acquisitionmanifest.AdaptiveSelectionTrustedManifest{}
	if _, err := BuildAdaptiveSelectionTrustedPlan(inputs); err == nil || !strings.Contains(err.Error(), "selection-trusted manifest prerequisite") {
		t.Fatalf("missing selection-trusted manifest error = %v", err)
	}
}

func TestAdaptiveSelectionTrustedPlanRejectsSelectionTrustReplay(t *testing.T) {
	inputs := adaptiveSelectionTrustedPlanFixture(t)
	inputs.SelectionTrustedManifestInputs.EvaluationUnix++
	if _, err := BuildAdaptiveSelectionTrustedPlan(inputs); err == nil {
		t.Fatal("replayed selection-trusted manifest evaluation admitted")
	}
}

func TestAdaptiveSelectionTrustedPlanRejectsSelectionTrustBindingDrift(t *testing.T) {
	inputs := adaptiveSelectionTrustedPlanFixture(t)
	inputs.SelectionTrustedManifest.FileSelectionEvidenceTrustBindingSHA256 = strings.Repeat("A", 64)
	if _, err := BuildAdaptiveSelectionTrustedPlan(inputs); err == nil {
		t.Fatal("selection-trust binding drift admitted")
	}
}

func TestAdaptiveSelectionTrustedPlanRejectsOutputAuthorityDrift(t *testing.T) {
	inputs := adaptiveSelectionTrustedPlanFixture(t)
	result, err := BuildAdaptiveSelectionTrustedPlan(inputs)
	if err != nil {
		t.Fatal(err)
	}
	result.Event182Authorized = true
	if err := ValidateAdaptiveSelectionTrustedPlan(result, inputs); err == nil {
		t.Fatal("Event182-widened selection-trusted plan validated")
	}
}

func adaptiveSelectionTrustedPlanFixture(t *testing.T) AdaptiveSelectionTrustedPlanInputs {
	t.Helper()
	planInputs := adaptiveTrustedPlanFixture(t)
	plan, err := BuildAdaptiveTrustedPlan(planInputs)
	if err != nil {
		t.Fatal(err)
	}
	manifestInputs := acquisitionmanifest.AdaptiveSelectionTrustedManifestInputs{
		Manifest:                   planInputs.AdaptiveManifest,
		Admission:                  planInputs.Admission,
		Envelope:                   planInputs.Envelope,
		AdaptiveEvidenceTrust:      planInputs.AdaptiveEvidenceTrust,
		HardwareProfile:            planInputs.HardwareProfile,
		Catalog:                    planInputs.Catalog,
		AdaptiveRequest:            planInputs.AdaptiveRequest,
		AdaptiveEvidence:           planInputs.AdaptiveEvidence,
		AdaptiveProposal:           planInputs.AdaptiveProposal,
		FileSelectionEvidenceTrust: planInputs.ManifestEvidenceTrust,
		EvaluationUnix:             planInputs.ManifestEvaluationUnix,
		ProposalBytes:              planInputs.ProposalBytes,
		SelectionBytes:             planInputs.SelectionBytes,
	}
	manifest, err := acquisitionmanifest.BuildAdaptiveSelectionTrustedManifest(manifestInputs)
	if err != nil {
		t.Fatal(err)
	}
	return AdaptiveSelectionTrustedPlanInputs{
		Plan:                           plan,
		PlanInputs:                     planInputs,
		SelectionTrustedManifest:       manifest,
		SelectionTrustedManifestInputs: manifestInputs,
	}
}
