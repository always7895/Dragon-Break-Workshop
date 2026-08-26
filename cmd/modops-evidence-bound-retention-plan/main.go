package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/retentionplan"
	"skyrimmodops/supervisor/internal/workproductindex"
)

func main() {
	if err := run(os.Args[1:], os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(args []string, stdout io.Writer) error {
	flags := flag.NewFlagSet("modops-evidence-bound-retention-plan", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	event134InputPath := flags.String("event134-input", "", "Event134 work-product/evidence input control document")
	event134IndexPath := flags.String("event134-index", "", "Event134 validated work-product/evidence index control document")
	retentionInputPath := flags.String("retention-input", "", "Event143 retention input control document")
	semanticEvidencePath := flags.String("semantic-evidence", "", "Event143 typed semantic-evidence bundle control document")
	if err := flags.Parse(args); err != nil {
		return fmt.Errorf("invalid arguments")
	}
	if flags.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}
	if *event134InputPath == "" || *event134IndexPath == "" || *retentionInputPath == "" {
		return fmt.Errorf("event134-input, event134-index, and retention-input are required")
	}

	event134Raw, err := retentionplan.ReadStableControlDocumentBytes(*event134InputPath)
	if err != nil {
		return fmt.Errorf("Event134 input admission: %w", err)
	}
	event134Index, _, err := retentionplan.ReadStrictJSONFile[workproductindex.IndexDocument](*event134IndexPath)
	if err != nil {
		return fmt.Errorf("Event134 index admission: %w", err)
	}
	retentionRaw, err := retentionplan.ReadStableControlDocumentBytes(*retentionInputPath)
	if err != nil {
		return fmt.Errorf("Event143 retention input admission: %w", err)
	}

	encoder := json.NewEncoder(stdout)
	encoder.SetEscapeHTML(false)
	encoder.SetIndent("", "  ")
	if *semanticEvidencePath != "" {
		semanticRaw, err := retentionplan.ReadStableControlDocumentBytes(*semanticEvidencePath)
		if err != nil {
			return fmt.Errorf("Event143 semantic evidence admission: %w", err)
		}
		admission, err := retentionplan.BuildWithTypedSemanticEvidenceRaw(retentionRaw, event134Raw, event134Index, semanticRaw)
		if err != nil {
			return err
		}
		if err := encoder.Encode(admission); err != nil {
			return fmt.Errorf("encode Event143 semantic evidence admission")
		}
		return nil
	}

	admission, err := retentionplan.BuildBoundToEvent134Raw(retentionRaw, event134Raw, event134Index)
	if err != nil {
		return err
	}
	if err := encoder.Encode(admission); err != nil {
		return fmt.Errorf("encode Event143 admission")
	}
	return nil
}
