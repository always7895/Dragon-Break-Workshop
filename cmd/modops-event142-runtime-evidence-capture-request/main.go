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
	admissionPath := flag.String("collector-admission", "", "Event142 validated runtime-evidence collector admission JSON")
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
	admission, err := modexpansion.ReadStrictJSONFile[modexpansion.RuntimeEvidenceCollectorContractAdmission](*admissionPath)
	if err != nil {
		return fmt.Errorf("collector admission input: %w", err)
	}
	request, err := modexpansion.BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, admission)
	if err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(request, "", "  ")
	if err != nil {
		return fmt.Errorf("encode Event142 runtime evidence capture request: %w", err)
	}
	fmt.Println(string(encoded))
	return nil
}
