package installcontractplanner

import (
	"sort"
)

func BuildFromRaw(event135Raw, event136InputRaw, event136Raw, inputRaw []byte) (OutputDocument, error) {
	e135, err := decodeStrict[Event135Document](event135Raw, "Event135 attestation document")
	if err != nil {
		return OutputDocument{}, err
	}
	if err := validateEvent135(e135.Value); err != nil {
		return OutputDocument{}, err
	}
	e136Input, err := decodeStrict[Event136InputDocument](event136InputRaw, "Event136 input document")
	if err != nil {
		return OutputDocument{}, err
	}
	mods, err := validateEvent136Input(e136Input.Value)
	if err != nil {
		return OutputDocument{}, err
	}
	e136, err := decodeStrict[Event136Document](event136Raw, "Event136 plan document")
	if err != nil {
		return OutputDocument{}, err
	}
	blocked136, err := validateEvent136(e136.Value, e136.SHA256, e136Input.SHA256, e135.SHA256, e135.Value.AttestationSHA256, mods)
	if err != nil {
		return OutputDocument{}, err
	}
	in, err := decodeStrict[InputDocument](inputRaw, "Event137 input document")
	if err != nil {
		return OutputDocument{}, err
	}
	facts, err := validateFacts(in.Value)
	if err != nil {
		return OutputDocument{}, err
	}

	fomodReviewByMod, generatorReviewByMod, err := validateReviewCoverage(in.Value, mods, blocked136)
	if err != nil {
		return OutputDocument{}, err
	}
	observations := make(map[string]Event135Observation, len(e135.Value.Observations))
	for _, observation := range e135.Value.Observations {
		observations[observation.ID] = observation
	}

	blocked := map[string]map[string]struct{}{}
	fomodOut := make([]ResolvedFOMOD, 0, len(fomodReviewByMod))
	generatorOut := make([]ResolvedGenerator, 0, len(generatorReviewByMod))
	fomodPlacements := 0
	nonStaticMods := 0
	for _, mod := range e136Input.Value.Mods {
		if mod.InstallMode == InstallModeStatic {
			continue
		}
		nonStaticMods++
		upstream := nonInstallerBlockers(blocked136[mod.ID])
		if len(upstream) > 0 {
			for _, code := range upstream {
				addBlocker(blocked, mod.ID, "upstream_"+code)
			}
			continue
		}
		switch mod.InstallMode {
		case InstallModeFOMOD:
			review, ok := fomodReviewByMod[mod.ID]
			if !ok {
				addBlocker(blocked, mod.ID, "fomod_contract_missing")
				continue
			}
			resolved, err := resolveFOMOD(mod, review, facts)
			if err != nil {
				addBlocker(blocked, mod.ID, "fomod_contract_invalid")
				continue
			}
			fomodPlacements += len(resolved.Placements)
			fomodOut = append(fomodOut, resolved)
		case InstallModeGenerator:
			review, ok := generatorReviewByMod[mod.ID]
			if !ok {
				addBlocker(blocked, mod.ID, "generator_contract_missing")
				continue
			}
			resolved, err := resolveGenerator(mod, review, observations)
			if err != nil {
				addBlocker(blocked, mod.ID, "generator_contract_invalid")
				continue
			}
			generatorOut = append(generatorOut, resolved)
		default:
			addBlocker(blocked, mod.ID, "unsupported_install_mode")
		}
	}

	sort.Slice(fomodOut, func(i, j int) bool { return fomodOut[i].ModID < fomodOut[j].ModID })
	sort.Slice(generatorOut, func(i, j int) bool { return generatorOut[i].ModID < generatorOut[j].ModID })
	blockedOut := flattenBlocked(blocked)

	out := OutputDocument{
		SchemaVersion:                   OutputSchemaVersion,
		Event:                           137,
		ParentEvent:                     136,
		SourceEvent135DocumentSHA256:    e135.SHA256,
		SourceEvent135AttestationSHA256: e135.Value.AttestationSHA256,
		SourceEvent136InputSHA256:       e136Input.SHA256,
		SourceEvent136DocumentSHA256:    e136.SHA256,
		SourceEvent136PlanSHA256:        e136.Value.PlanSHA256,
		InputDocumentSHA256:             in.SHA256,
		FOMODContracts:                  fomodOut,
		GeneratorContracts:              generatorOut,
		BlockedMods:                     blockedOut,
		Counts: Counts{
			NonStaticMods:      nonStaticMods,
			FOMODContracts:     len(fomodOut),
			GeneratorContracts: len(generatorOut),
			FOMODPlacements:    fomodPlacements,
			BlockedMods:        len(blockedOut),
		},
		ContractSetAdmissible: len(blockedOut) == 0,
		Safety: SafetyBoundary{
			DevelopmentOnly:                         true,
			PlanningOnly:                            true,
			ExactUpstreamBindingRequired:            true,
			DeterministicFOMODInterpretation:        true,
			FOMODFactEvidenceBindingRequired:        true,
			GeneratorToolAttestationRequired:        true,
			GeneratorOutputProvenanceRequired:       true,
			UnsupportedInstallerBehaviorFailsClosed: true,
			MutationAuthorized:                      false,
			GameMO2FilesystemReadAuthorized:         false,
			FilesystemWriteAuthorized:               false,
			ProviderCallsAuthorized:                 false,
			NetworkCallsAuthorized:                  false,
			ProcessTerminationAuthorized:            false,
			InstallationAuthorized:                  false,
			FormalProfileWriteAuthorized:            false,
			MODActivationAuthorized:                 false,
			LOOTExecutionAuthorized:                 false,
			LoadOrderPlanningAuthorized:             false,
			LoadOrderApplyAuthorized:                false,
			RuntimeSupervisorIntegrationAuthorized:  false,
			CloudAutomaticInvocation:                false,
			SourcePromotionToMainAuthorized:         false,
		},
	}
	sha, err := contractSetSHA(out)
	if err != nil {
		return OutputDocument{}, err
	}
	out.ContractSetSHA256 = sha
	return out, nil
}
