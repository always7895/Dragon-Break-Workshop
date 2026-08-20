package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/destinationadmission"
)

func main() {
	planPath := flag.String("materialization-plan", "", "path to Event114 immutable materialization plan JSON")
	destinationRoot := flag.String("destination-root", "", "proposed new destination root; path is inspected but never serialized")
	maxOperationCount := flag.Int("max-operation-count", 0, "maximum planned operation count")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes allowed for any one planned file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum bytes allowed across the planned destination")
	flag.Parse()

	if *planPath == "" || *destinationRoot == "" || *maxOperationCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "materialization-plan, destination-root, and all admission limits are required")
		os.Exit(2)
	}
	planBytes, err := os.ReadFile(*planPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event114 immutable materialization plan")
		os.Exit(1)
	}
	result, err := destinationadmission.Inspect(planBytes, destinationadmission.Options{
		DestinationRoot:   *destinationRoot,
		MaxOperationCount: *maxOperationCount,
		MaxFileBytes:      *maxFileBytes,
		MaxTotalBytes:     *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "destination admission failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event115 destination admission result")
		os.Exit(1)
	}
}
