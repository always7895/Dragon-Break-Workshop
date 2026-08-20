package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/layoutpreflight"
)

func main() {
	resolutionPath := flag.String("layout-resolution", "", "path to Event112 reviewed static layout resolution JSON")
	stagingRoot := flag.String("staging-root", "", "existing isolated staging root containing selected source files")
	maxPlacementCount := flag.Int("max-placement-count", 0, "maximum resolved placement count allowed during preflight")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes allowed for any selected staged source file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum aggregate bytes allowed across selected staged source files")
	flag.Parse()

	if *resolutionPath == "" || *stagingRoot == "" || *maxPlacementCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "layout-resolution, staging-root, and all verification limits are required")
		os.Exit(2)
	}
	resolutionBytes, err := os.ReadFile(*resolutionPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event112 static layout resolution")
		os.Exit(1)
	}
	result, err := layoutpreflight.Verify(resolutionBytes, layoutpreflight.Options{
		StagingRoot:       *stagingRoot,
		MaxPlacementCount: *maxPlacementCount,
		MaxFileBytes:      *maxFileBytes,
		MaxTotalBytes:     *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "materialization preflight failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event113 materialization preflight")
		os.Exit(1)
	}
}
