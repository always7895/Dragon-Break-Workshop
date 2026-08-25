package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/modexpansion"
)

func main() {
	if err := run(os.Args[1:], os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(args []string, stdout io.Writer) error {
	flags := flag.NewFlagSet("modops-replacement-migration-admission", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	ontologyPath := flags.String("feature-ontology", "", "Event142 authoritative Foundation V1 feature ontology JSON")
	baselinePath := flags.String("baseline", "", "Event142 validated baseline set graph JSON")
	bundlePath := flags.String("migration-bundle", "", "Event142 replacement migration bundle JSON")
	invalidationPath := flags.String("invalidation-graph", "", "Event142 replacement invalidation graph JSON")
	if err := flags.Parse(args); err != nil {
		return fmt.Errorf("invalid arguments")
	}
	if flags.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}
	if *ontologyPath == "" || *baselinePath == "" || *bundlePath == "" || *invalidationPath == "" {
		return fmt.Errorf("feature-ontology, baseline, migration-bundle, and invalidation-graph are required")
	}

	ontology, err := modexpansion.ReadStrictJSONFile[modexpansion.FeatureOntology](*ontologyPath)
	if err != nil {
		return fmt.Errorf("feature ontology input: %w", err)
	}
	baseline, err := modexpansion.ReadStrictJSONFile[modexpansion.BaselineSetGraph](*baselinePath)
	if err != nil {
		return fmt.Errorf("baseline input: %w", err)
	}
	bundle, err := modexpansion.ReadStrictJSONFile[modexpansion.ReplacementMigrationBundle](*bundlePath)
	if err != nil {
		return fmt.Errorf("migration bundle input: %w", err)
	}
	invalidation, err := modexpansion.ReadStrictJSONFile[modexpansion.ReplacementInvalidationGraph](*invalidationPath)
	if err != nil {
		return fmt.Errorf("invalidation graph input: %w", err)
	}

	admission, err := modexpansion.AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, invalidation)
	if err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(admission, "", "  ")
	if err != nil {
		return fmt.Errorf("encode replacement migration admission: %w", err)
	}
	if _, err := fmt.Fprintln(stdout, string(encoded)); err != nil {
		return fmt.Errorf("write replacement migration admission")
	}
	return nil
}
