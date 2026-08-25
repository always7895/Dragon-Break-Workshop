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
	pressurePlanPath := flag.String("pressure-bound-plan", "", "Event142 pressure-bound expansion plan JSON")
	reviewBundlePath := flag.String("canary-review-bundle", "", "Event142 execution-neutral canary/rollback/cleanup review bundle JSON")
	flag.Parse()
	if flag.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}

	pressurePlan, err := modexpansion.ReadStrictJSONFile[modexpansion.PressureBoundExpansionPlan](*pressurePlanPath)
	if err != nil {
		return fmt.Errorf("pressure-bound plan input: %w", err)
	}
	bundle, err := modexpansion.ReadStrictJSONFile[modexpansion.CanaryReviewBundle](*reviewBundlePath)
	if err != nil {
		return fmt.Errorf("canary review bundle input: %w", err)
	}
	proposal, err := modexpansion.BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(proposal, "", "  ")
	if err != nil {
		return fmt.Errorf("encode canary rollback cleanup proposal: %w", err)
	}
	fmt.Println(string(encoded))
	return nil
}
