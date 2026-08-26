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
	developmentBundlePath := flag.String("development-bundle", "", "Event142 validated execution-neutral development planning bundle JSON")
	canaryProposalPath := flag.String("canary-proposal", "", "Event142 canary rollback cleanup proposal JSON")
	flag.Parse()
	if flag.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}

	developmentBundle, err := modexpansion.ReadStrictJSONFile[modexpansion.DevelopmentPlanningBundle](*developmentBundlePath)
	if err != nil {
		return fmt.Errorf("development bundle input: %w", err)
	}
	canaryProposal, err := modexpansion.ReadStrictJSONFile[modexpansion.CanaryRollbackCleanupProposal](*canaryProposalPath)
	if err != nil {
		return fmt.Errorf("canary proposal input: %w", err)
	}
	handoff, err := modexpansion.BuildEvent142RuntimeEvidenceHandoff(developmentBundle, canaryProposal)
	if err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(handoff, "", "  ")
	if err != nil {
		return fmt.Errorf("encode Event142 runtime evidence handoff: %w", err)
	}
	fmt.Println(string(encoded))
	return nil
}
