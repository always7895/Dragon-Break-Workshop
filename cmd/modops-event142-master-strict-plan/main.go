package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/modexpansion"
	"skyrimmodops/supervisor/internal/modlistplanner"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		if errors.Is(err, modexpansion.ErrExpansionInfeasible) {
			os.Exit(2)
		}
		os.Exit(1)
	}
}

func run() error {
	ontologyPath := flag.String("feature-ontology", "", "Event142 authoritative Foundation V1 feature ontology JSON")
	foundationPath := flag.String("foundation-reference", "", "Event142 accepted Foundation V1 reference JSON")
	baselinePath := flag.String("baseline", "", "Event142 baseline set graph JSON")
	catalogPath := flag.String("catalog", "", "candidate catalog JSON")
	adaptivePath := flag.String("adaptive-evidence", "", "Event141 adaptive evidence JSON array")
	resourcePath := flag.String("resource-evidence", "", "Event142 aggregate resource evidence JSON array")
	detailedPath := flag.String("detailed-resource-evidence", "", "Event142 detailed resource decomposition JSON array")
	pressurePath := flag.String("hardware-pressure-evidence", "", "Event142 conservative hardware-pressure evidence JSON")
	replacementPath := flag.String("replacement-graph", "", "Event142 replacement set graph JSON")
	requestPath := flag.String("request", "", "Event142 expansion request JSON")
	flag.Parse()
	if flag.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}

	ontology, err := modexpansion.ReadStrictJSONFile[modexpansion.FeatureOntology](*ontologyPath)
	if err != nil {
		return fmt.Errorf("feature ontology input: %w", err)
	}
	foundation, err := modexpansion.ReadStrictJSONFile[modexpansion.FoundationReference](*foundationPath)
	if err != nil {
		return fmt.Errorf("foundation reference input: %w", err)
	}
	baseline, err := modexpansion.ReadStrictJSONFile[modexpansion.BaselineSetGraph](*baselinePath)
	if err != nil {
		return fmt.Errorf("baseline input: %w", err)
	}
	catalog, err := modexpansion.ReadStrictJSONFile[modlistplanner.Catalog](*catalogPath)
	if err != nil {
		return fmt.Errorf("catalog input: %w", err)
	}
	adaptive, err := modexpansion.ReadStrictJSONFile[[]modlistplanner.AdaptiveEvidence](*adaptivePath)
	if err != nil {
		return fmt.Errorf("adaptive evidence input: %w", err)
	}
	resources, err := modexpansion.ReadStrictJSONFile[[]modexpansion.ResourceEvidence](*resourcePath)
	if err != nil {
		return fmt.Errorf("resource evidence input: %w", err)
	}
	detailed, err := modexpansion.ReadStrictJSONFile[[]modexpansion.DetailedResourceEvidence](*detailedPath)
	if err != nil {
		return fmt.Errorf("detailed resource evidence input: %w", err)
	}
	pressure, err := modexpansion.ReadStrictJSONFile[modexpansion.HardwarePressureEvidence](*pressurePath)
	if err != nil {
		return fmt.Errorf("hardware pressure evidence input: %w", err)
	}
	replacements, err := modexpansion.ReadStrictJSONFile[modexpansion.ReplacementSetGraph](*replacementPath)
	if err != nil {
		return fmt.Errorf("replacement graph input: %w", err)
	}
	request, err := modexpansion.ReadStrictJSONFile[modexpansion.ExpansionRequest](*requestPath)
	if err != nil {
		return fmt.Errorf("request input: %w", err)
	}

	plan, planErr := modexpansion.PlanExpansionDeltaMasterStrict(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if plan.SchemaVersion != "" {
		encoded, err := json.MarshalIndent(plan, "", "  ")
		if err != nil {
			return fmt.Errorf("encode master strict pressure-bound expansion plan: %w", err)
		}
		fmt.Println(string(encoded))
	}
	if planErr != nil {
		return planErr
	}
	return nil
}
