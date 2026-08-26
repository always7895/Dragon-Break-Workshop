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
	provenancePath := flag.String("collector-provenance", "", "Event142 execution-neutral runtime-evidence collector provenance JSON")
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
	admission, err := modexpansion.AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(admission, "", "  ")
	if err != nil {
		return fmt.Errorf("encode Event142 runtime evidence collector contract admission: %w", err)
	}
	fmt.Println(string(encoded))
	return nil
}
