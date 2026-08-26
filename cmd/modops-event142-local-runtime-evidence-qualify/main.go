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
	packetPath := flag.String("runtime-evidence-packet", "", "Event142 local Windows runtime-evidence packet JSON")
	executionPath := flag.String("local-execution-attestation", "", "Event142 independently reviewed local execution attestation JSON")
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
	packet, err := modexpansion.ReadStrictJSONFile[modexpansion.FutureRuntimeEvidencePacket](*packetPath)
	if err != nil {
		return fmt.Errorf("runtime evidence packet input: %w", err)
	}
	execution, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceLocalExecutionAttestation](*executionPath)
	if err != nil {
		return fmt.Errorf("local execution attestation input: %w", err)
	}
	qualification, err := modexpansion.QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(qualification, "", "  ")
	if err != nil {
		return fmt.Errorf("encode Event142 local runtime evidence qualification: %w", err)
	}
	fmt.Println(string(encoded))
	return nil
}
