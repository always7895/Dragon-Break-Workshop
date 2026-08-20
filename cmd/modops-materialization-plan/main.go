package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/materializationplan"
)

func main() {
	preflightPath := flag.String("preflight", "", "path to Event113 materialization preflight JSON")
	maxOperationCount := flag.Int("max-operation-count", 0, "maximum planned copy operation count")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes allowed for any planned file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum bytes allowed across the immutable plan")
	flag.Parse()

	if *preflightPath == "" || *maxOperationCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "preflight and all planning limits are required")
		os.Exit(2)
	}
	preflightBytes, err := os.ReadFile(*preflightPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event113 materialization preflight")
		os.Exit(1)
	}
	plan, err := materializationplan.Build(preflightBytes, materializationplan.Options{
		MaxOperationCount: *maxOperationCount,
		MaxFileBytes:      *maxFileBytes,
		MaxTotalBytes:     *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "materialization plan failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(plan); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event114 materialization plan")
		os.Exit(1)
	}
}
