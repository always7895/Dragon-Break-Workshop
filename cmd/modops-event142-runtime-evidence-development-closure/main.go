package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/modexpansion"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run() error {
	handoffPath := flag.String("handoff", "", "Event142 validated future-runtime-evidence handoff JSON")
	provenancePath := flag.String("collector-provenance", "", "Event142 validated runtime-evidence collector provenance JSON")
	collectorAdmissionPath := flag.String("collector-admission", "", "Event142 validated runtime-evidence collector admission JSON")
	requestPath := flag.String("capture-request", "", "Event142 validated local Windows runtime-evidence capture request JSON")
	authorizationPath := flag.String("authorization-evidence", "", "Event142 local capture authorization evidence JSON")
	authorizationAdmissionPath := flag.String("authorization-admission", "", "Event142 validated local capture authorization admission JSON")
	feasibilityPath := flag.String("manual-feasibility", "", "Event142 validated manual-local-evidence feasibility bundle JSON")
	captureBundlePath := flag.String("manual-capture-bundle", "", "Event142 validated manual-local-evidence capture bundle JSON")
	gateRequestPath := flag.String("manual-gate-request", "", "Event142 validated manual-local runtime gate request JSON")
	blockadePath := flag.String("qualification-blockade", "", "Event142 validated runtime-evidence qualification blockade JSON")
	flag.Parse()
	if flag.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}

	handoff, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceHandoff](*handoffPath)
	if err != nil {
		return fmt.Errorf("runtime evidence handoff input: %w", err)
	}
	provenance, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceCollectorProvenance](*provenancePath)
	if err != nil {
		return fmt.Errorf("collector provenance input: %w", err)
	}
	collectorAdmission, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceCollectorContractAdmission](*collectorAdmissionPath)
	if err != nil {
		return fmt.Errorf("collector admission input: %w", err)
	}
	request, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceCaptureRequest](*requestPath)
	if err != nil {
		return fmt.Errorf("capture request input: %w", err)
	}
	authorization, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceCaptureAuthorizationEvidence](*authorizationPath)
	if err != nil {
		return fmt.Errorf("authorization evidence input: %w", err)
	}
	authorizationAdmission, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceCaptureAuthorizationAdmission](*authorizationAdmissionPath)
	if err != nil {
		return fmt.Errorf("authorization admission input: %w", err)
	}
	feasibility, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceManualFeasibilityBundle](*feasibilityPath)
	if err != nil {
		return fmt.Errorf("manual feasibility input: %w", err)
	}
	captureBundle, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceManualCaptureBundle](*captureBundlePath)
	if err != nil {
		return fmt.Errorf("manual capture bundle input: %w", err)
	}
	gateRequest, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceManualGateRequest](*gateRequestPath)
	if err != nil {
		return fmt.Errorf("manual gate request input: %w", err)
	}
	blockade, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceQualificationBlockade](*blockadePath)
	if err != nil {
		return fmt.Errorf("qualification blockade input: %w", err)
	}

	closure, err := modexpansion.BuildEvent142RuntimeEvidenceDevelopmentClosure(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade)
	if err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(closure, "", "  ")
	if err != nil {
		return fmt.Errorf("encode Event142 runtime evidence development closure: %w", err)
	}
	fmt.Println(string(encoded))
	return nil
}
