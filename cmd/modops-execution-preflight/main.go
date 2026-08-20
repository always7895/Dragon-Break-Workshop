package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/executionpreflight"
)

func main() {
	planPath := flag.String("materialization-plan", "", "path to Event114 immutable materialization plan JSON")
	admissionPath := flag.String("destination-admission", "", "path to Event115 destination admission JSON")
	stagingRoot := flag.String("staging-root", "", "existing isolated staged source root")
	destinationRoot := flag.String("destination-root", "", "absent isolated destination root to re-admit")
	destinationID := flag.String("destination-id", "", "opaque destination leaf identity")
	maxOperationCount := flag.Int("max-operation-count", 0, "maximum materialization operation count")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes allowed for any one source file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum aggregate bytes allowed")
	flag.Parse()

	if *planPath == "" || *admissionPath == "" || *stagingRoot == "" || *destinationRoot == "" || *destinationID == "" || *maxOperationCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "materialization-plan, destination-admission, staging-root, destination-root, destination-id, and all verification limits are required")
		os.Exit(2)
	}
	planBytes, err := os.ReadFile(*planPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event114 materialization plan")
		os.Exit(1)
	}
	admissionBytes, err := os.ReadFile(*admissionPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event115 destination admission")
		os.Exit(1)
	}
	result, err := executionpreflight.Inspect(planBytes, admissionBytes, executionpreflight.Options{
		StagingRoot:       *stagingRoot,
		DestinationRoot:   *destinationRoot,
		DestinationID:     *destinationID,
		MaxOperationCount: *maxOperationCount,
		MaxFileBytes:      *maxFileBytes,
		MaxTotalBytes:     *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "execution preflight failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event116 execution preflight")
		os.Exit(1)
	}
}
