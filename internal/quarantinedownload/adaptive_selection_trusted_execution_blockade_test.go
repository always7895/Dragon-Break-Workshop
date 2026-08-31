package quarantinedownload

import (
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/downloadplan"
)

func TestAdaptiveSelectionTrustedExecutionBlockadeRequiresSelectionTrustedPlanAndDeniesAuthority(t *testing.T) {
	trustedInputs := adaptiveSelectionTrustedExecutionBlockadeFixture(t)
	trustedPlan, err := downloadplan.BuildAdaptiveSelectionTrustedPlan(trustedInputs)
	if err != nil {
		t.Fatal(err)
	}
	inputs := AdaptiveSelectionTrustedExecutionBlockadeInputs{
		TrustedPlan:       trustedPlan,
		TrustedPlanInputs: trustedInputs,
		PlanBytes:         adaptiveExecutionBlockadeJSON(t, trustedPlan.Plan.Plan),
	}
	result, err := BuildAdaptiveSelectionTrustedExecutionBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAdaptiveSelectionTrustedExecutionBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.SchemaVersion != AdaptiveSelectionTrustedExecutionBlockadeSchemaVersion ||
		result.SelectionTrustedPlanBindingSHA256 != trustedPlan.BindingSHA256 ||
		result.AdaptiveTrustedPlanBindingSHA256 != trustedPlan.AdaptiveTrustedPlanBindingSHA256 ||
		result.SelectionTrustedManifestBindingSHA256 != trustedPlan.SelectionTrustedManifestBindingSHA256 ||
		result.FileSelectionEvidenceTrustBindingSHA256 != trustedPlan.FileSelectionEvidenceTrustBindingSHA256 ||
		result.AcquisitionManifestDocumentSHA256 != trustedPlan.AcquisitionManifestDocumentSHA256 ||
		result.LinkResolutionTrustBindingSHA256 != trustedPlan.LinkResolutionTrustBindingSHA256 ||
		result.DownloadPlanDocumentSHA256 != sha256Upper(inputs.PlanBytes) ||
		result.DownloadPlanSHA256 != trustedPlan.DownloadPlanSHA256 ||
		result.ManifestEvaluationUnix != trustedPlan.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != trustedPlan.LinkResolutionEvaluationUnix ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly ||
		!result.Blocked || result.BlockReason != AdaptiveSelectionTrustedExecutionBlockadeReason ||
		result.BindingSHA256 == "" || adaptiveSelectionTrustedExecutionAuthorityOpen(result) {
		t.Fatalf("selection-trusted execution blockade widened authority or drifted identity: %#v", result)
	}
}

func TestAdaptiveSelectionTrustedExecutionBlockadeRejectsUntrustedSelectionPlan(t *testing.T) {
	trustedInputs := adaptiveSelectionTrustedExecutionBlockadeFixture(t)
	trustedPlan, err := downloadplan.BuildAdaptiveSelectionTrustedPlan(trustedInputs)
	if err != nil {
		t.Fatal(err)
	}
	for name, mutate := range map[string]func(*downloadplan.AdaptiveSelectionTrustedPlan){
		"selection trust binding": func(plan *downloadplan.AdaptiveSelectionTrustedPlan) {
			plan.FileSelectionEvidenceTrustBindingSHA256 = strings.Repeat("F", 64)
		},
		"authority": func(plan *downloadplan.AdaptiveSelectionTrustedPlan) {
			plan.Event182Authorized = true
		},
	} {
		candidate := trustedPlan
		mutate(&candidate)
		if _, err := BuildAdaptiveSelectionTrustedExecutionBlockade(AdaptiveSelectionTrustedExecutionBlockadeInputs{
			TrustedPlan:       candidate,
			TrustedPlanInputs: trustedInputs,
			PlanBytes:         adaptiveExecutionBlockadeJSON(t, trustedPlan.Plan.Plan),
		}); err == nil {
			t.Fatalf("%s drift was admitted", name)
		}
	}
}

func TestAdaptiveSelectionTrustedExecutionBlockadeRejectsAmbiguousOrDriftedPlanBytes(t *testing.T) {
	trustedInputs := adaptiveSelectionTrustedExecutionBlockadeFixture(t)
	trustedPlan, err := downloadplan.BuildAdaptiveSelectionTrustedPlan(trustedInputs)
	if err != nil {
		t.Fatal(err)
	}
	planBytes := adaptiveExecutionBlockadeJSON(t, trustedPlan.Plan.Plan)
	for name, candidate := range map[string][]byte{
		"duplicate": []byte(strings.Replace(string(planBytes), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":   []byte(strings.Replace(string(planBytes), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"drift":     []byte(strings.Replace(string(planBytes), `"plan_only":true`, `"plan_only":false`, 1)),
	} {
		if _, err := BuildAdaptiveSelectionTrustedExecutionBlockade(AdaptiveSelectionTrustedExecutionBlockadeInputs{
			TrustedPlan:       trustedPlan,
			TrustedPlanInputs: trustedInputs,
			PlanBytes:         candidate,
		}); err == nil {
			t.Fatalf("%s plan bytes admitted", name)
		}
	}
}

func TestAdaptiveSelectionTrustedExecutionBlockadeRejectsOutputAuthorityDrift(t *testing.T) {
	trustedInputs := adaptiveSelectionTrustedExecutionBlockadeFixture(t)
	trustedPlan, err := downloadplan.BuildAdaptiveSelectionTrustedPlan(trustedInputs)
	if err != nil {
		t.Fatal(err)
	}
	inputs := AdaptiveSelectionTrustedExecutionBlockadeInputs{
		TrustedPlan:       trustedPlan,
		TrustedPlanInputs: trustedInputs,
		PlanBytes:         adaptiveExecutionBlockadeJSON(t, trustedPlan.Plan.Plan),
	}
	result, err := BuildAdaptiveSelectionTrustedExecutionBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	result.ProviderCallsAuthorized = true
	if err := ValidateAdaptiveSelectionTrustedExecutionBlockade(result, inputs); err == nil {
		t.Fatal("provider-call authority drift validated")
	}
}

func adaptiveSelectionTrustedExecutionBlockadeFixture(t *testing.T) downloadplan.AdaptiveSelectionTrustedPlanInputs {
	t.Helper()
	baseInputs := adaptiveExecutionBlockadeFixture(t)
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
	return downloadplan.AdaptiveSelectionTrustedPlanInputs{
		Plan:                           adaptivePlan,
		PlanInputs:                     baseInputs,
		SelectionTrustedManifest:       selectionTrustedManifest,
		SelectionTrustedManifestInputs: manifestInputs,
	}
}
