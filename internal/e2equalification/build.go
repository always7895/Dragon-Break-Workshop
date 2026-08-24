package e2equalification

import (
	"fmt"
	"reflect"
	"sort"

	"skyrimmodops/supervisor/internal/loadorderplan"
)

func BuildFromRaw(event135Raw, event136InputRaw, event136Raw, event137InputRaw, event137Raw, event138InputRaw, event138Raw, event139InputRaw, event139Raw, inputRaw []byte) (OutputDocument, error) {
	rebuilt139, err := loadorderplan.BuildFromRaw(event135Raw, event136InputRaw, event136Raw, event137InputRaw, event137Raw, event138InputRaw, event138Raw, event139InputRaw)
	if err != nil {
		return OutputDocument{}, fmt.Errorf("rebuild Event139: %w", err)
	}
	e139, err := decodeStrict[loadorderplan.OutputDocument](event139Raw, "Event139 load-order candidate and patch plan")
	if err != nil {
		return OutputDocument{}, err
	}
	if !reflect.DeepEqual(rebuilt139, e139.Value) {
		return OutputDocument{}, fmt.Errorf("Event139 document does not equal independent rebuild")
	}
	if err := validateEvent139Safety(e139.Value.Safety); err != nil {
		return OutputDocument{}, err
	}
	in, err := decodeStrict[InputDocument](inputRaw, "Event140 qualification input")
	if err != nil {
		return OutputDocument{}, err
	}
	if in.Value.SchemaVersion != InputSchemaVersion {
		return OutputDocument{}, fmt.Errorf("unexpected Event140 input schema")
	}
	return buildQualification(e139.Value, e139.SHA256, in.Value, in.SHA256)
}

func buildQualification(plan loadorderplan.OutputDocument, event139DocumentSHA string, in InputDocument, inputSHA string) (OutputDocument, error) {
	if len(in.ScenarioResults) != len(RequiredScenarios) {
		return OutputDocument{}, fmt.Errorf("Event140 scenario coverage is incomplete")
	}
	qualifications := make([]ScenarioQualification, 0, len(RequiredScenarios))
	passed := 0
	for i, req := range RequiredScenarios {
		result := in.ScenarioResults[i]
		if result.Scenario != req.Code {
			return OutputDocument{}, fmt.Errorf("Event140 scenarios must exactly match required sorted coverage")
		}
		if !validSHA(result.InputStateSHA256) || !validSHA(result.EvidenceSHA256) {
			return OutputDocument{}, fmt.Errorf("invalid scenario hash for %s", result.Scenario)
		}
		if !result.Completed || !result.NoProductionWrite {
			return OutputDocument{}, fmt.Errorf("scenario %s is incomplete or observed a production write", result.Scenario)
		}
		if result.ExpectedOutcome != req.ExpectedOutcome || result.ObservedOutcome != req.ExpectedOutcome {
			return OutputDocument{}, fmt.Errorf("scenario %s outcome mismatch", result.Scenario)
		}
		if req.RequiresRollback {
			if !result.RollbackVerified || !result.StateEquivalentAfter {
				return OutputDocument{}, fmt.Errorf("scenario %s requires verified equivalent-state rollback", result.Scenario)
			}
		} else if result.RollbackVerified || result.StateEquivalentAfter {
			return OutputDocument{}, fmt.Errorf("scenario %s must not claim rollback evidence", result.Scenario)
		}
		qualifications = append(qualifications, ScenarioQualification{
			Scenario:             result.Scenario,
			InputStateSHA256:     result.InputStateSHA256,
			EvidenceSHA256:       result.EvidenceSHA256,
			ExpectedOutcome:      result.ExpectedOutcome,
			ObservedOutcome:      result.ObservedOutcome,
			RollbackVerified:     result.RollbackVerified,
			StateEquivalentAfter: result.StateEquivalentAfter,
			Passed:               true,
		})
		passed++
	}
	if !sort.SliceIsSorted(in.ScenarioResults, func(i, j int) bool { return in.ScenarioResults[i].Scenario < in.ScenarioResults[j].Scenario }) {
		return OutputDocument{}, fmt.Errorf("Event140 scenarios must be strictly sorted")
	}
	if err := validatePrivacyGate(in.PrivacyGate); err != nil {
		return OutputDocument{}, err
	}

	out := OutputDocument{
		SchemaVersion:                  OutputSchemaVersion,
		Event:                          140,
		ParentEvent:                    139,
		SourceEvent139DocumentSHA256:   event139DocumentSHA,
		SourceEvent139PlanSHA256:       plan.LoadOrderPlanSHA256,
		SourceEvent139InputSHA256:      plan.InputDocumentSHA256,
		InputDocumentSHA256:            inputSHA,
		ScenarioQualifications:         qualifications,
		PrivacyGate:                    in.PrivacyGate,
		Counts: Counts{
			RequiredScenarios: len(RequiredScenarios),
			PassedScenarios:   passed,
			PrivacyFindings:   in.PrivacyGate.PrivacyFindings,
			SecretFindings:    in.PrivacyGate.SecretFindings,
		},
		UpstreamPlanAdmissible:         plan.LoadOrderPlanAdmissible,
		DevelopmentQualificationPassed: passed == len(RequiredScenarios),
		InstallationReady:              false,
		PublicSnapshotReady:            false,
		Safety: SafetyBoundary{
			DevelopmentOnly:                        true,
			QualificationOnly:                      true,
			ExactEvent139RebuildRequired:           true,
			ExactRequiredScenarioCoverageRequired:  true,
			DeterministicReplayRequired:            true,
			RollbackRecoveryRequired:               true,
			FailClosedFaultInjectionRequired:       true,
			PublicCleanExportRequired:              true,
			PublicPrivacyScanRequired:              true,
			GameMO2FilesystemReadAuthorized:        false,
			FilesystemWriteAuthorized:              false,
			ProviderCallsAuthorized:                false,
			NetworkCallsAuthorized:                 false,
			ProcessTerminationAuthorized:           false,
			InstallationAuthorized:                 false,
			FormalProfileWriteAuthorized:           false,
			MODActivationAuthorized:                false,
			LOOTExecutionAuthorized:                false,
			LoadOrderPlanningAuthorized:            true,
			LoadOrderApplyAuthorized:               false,
			PatchGenerationAuthorized:              false,
			RuntimeSupervisorIntegrationAuthorized: false,
			CloudAutomaticInvocation:               false,
			SourcePromotionToMainAuthorized:        false,
			PublicSnapshotAuthorized:               false,
		},
	}
	sha, err := qualificationSHA(out)
	if err != nil {
		return OutputDocument{}, err
	}
	out.DevelopmentQualificationSHA256 = sha
	return out, nil
}

func validateEvent139Safety(s loadorderplan.SafetyBoundary) error {
	if !s.DevelopmentOnly || !s.PlanningOnly || !s.ExactEvent138RebuildRequired || !s.ExactPluginReviewCoverageRequired || !s.DeterministicTopologicalOrderRequired || !s.CompletePatchRequirementSetRequired || !s.LoadOrderPlanningAuthorized {
		return fmt.Errorf("Event139 required safety invariant is disabled")
	}
	if s.ConflictWinnerSelectionAuthorized || s.PatchGenerationAuthorized || s.GameMO2FilesystemReadAuthorized || s.FilesystemWriteAuthorized || s.ProviderCallsAuthorized || s.NetworkCallsAuthorized || s.ProcessTerminationAuthorized || s.InstallationAuthorized || s.FormalProfileWriteAuthorized || s.MODActivationAuthorized || s.LOOTExecutionAuthorized || s.LoadOrderApplyAuthorized || s.RuntimeSupervisorIntegrationAuthorized || s.CloudAutomaticInvocation || s.SourcePromotionToMainAuthorized {
		return fmt.Errorf("Event139 production safety boundary is open")
	}
	return nil
}

func validatePrivacyGate(g PrivacyGate) error {
	if !g.CleanExportRequiredBeforePublicSnapshot || !g.CheckPublicPrivacyRequiredBeforePublicSnapshot {
		return fmt.Errorf("public snapshot privacy gates must remain required")
	}
	if g.PublicSnapshotCreated {
		return fmt.Errorf("Event140 must not create a public snapshot")
	}
	if g.PrivacyFindings != 0 || g.SecretFindings != 0 {
		return fmt.Errorf("privacy or secret finding blocks Event140 qualification")
	}
	if !validSHA(g.EvidenceSHA256) {
		return fmt.Errorf("invalid privacy gate evidence hash")
	}
	return nil
}

func qualificationSHA(out OutputDocument) (string, error) {
	copy := out
	copy.DevelopmentQualificationSHA256 = ""
	return canonicalSHA(copy)
}
