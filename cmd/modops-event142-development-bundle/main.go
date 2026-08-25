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
	canaryReviewBundlePath := flag.String("canary-review-bundle", "", "Event142 execution-neutral canary review bundle JSON")
	canaryProposalPath := flag.String("canary-proposal", "", "Event142 canary rollback cleanup proposal JSON")
	flag.Parse()
	if flag.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}

	pressurePlan, err := modexpansion.ReadStrictJSONFile[modexpansion.PressureBoundExpansionPlan](*pressurePlanPath)
	if err != nil {
		return fmt.Errorf("pressure-bound plan input: %w", err)
	}
	canaryReviewBundle, err := modexpansion.ReadStrictJSONFile[modexpansion.CanaryReviewBundle](*canaryReviewBundlePath)
	if err != nil {
		return fmt.Errorf("canary review bundle input: %w", err)
	}
	canaryProposal, err := modexpansion.ReadStrictJSONFile[modexpansion.CanaryRollbackCleanupProposal](*canaryProposalPath)
	if err != nil {
		return fmt.Errorf("canary proposal input: %w", err)
	}
	bundle, err := modexpansion.BuildEvent142DevelopmentPlanningBundle(pressurePlan, canaryReviewBundle, canaryProposal)
	if err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(bundle, "", "  ")
	if err != nil {
		return fmt.Errorf("encode Event142 development planning bundle: %w", err)
	}
	fmt.Println(string(encoded))
	return nil
}
