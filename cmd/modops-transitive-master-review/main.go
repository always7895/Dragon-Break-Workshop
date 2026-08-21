package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/transitivemasterreview"
)

func main() {
	frontierPath := flag.String("dependency-frontier", "", "path to Event127 external master dependency frontier JSON")
	reviewPath := flag.String("review", "", "path to Event128 transitive master review JSON")
	maxExternalMasters := flag.Int("max-external-masters", 0, "maximum verified external master count accepted from Event127")
	maxFrontierMasters := flag.Int("max-frontier-masters", 0, "maximum unresolved transitive master count")
	maxMasterReferences := flag.Int("max-master-references", 0, "maximum master references accepted from Event127")
	maxReviewRationaleBytes := flag.Int("max-review-rationale-bytes", 0, "maximum UTF-8 bytes allowed for each review rationale")
	flag.Parse()

	if *frontierPath == "" || *reviewPath == "" || *maxExternalMasters <= 0 || *maxFrontierMasters <= 0 || *maxMasterReferences <= 0 || *maxReviewRationaleBytes <= 0 {
		fmt.Fprintln(os.Stderr, "dependency-frontier, review, and all verification limits are required")
		os.Exit(2)
	}
	frontierBytes, err := os.ReadFile(*frontierPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event127 dependency frontier")
		os.Exit(1)
	}
	reviewBytes, err := os.ReadFile(*reviewPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event128 transitive master review")
		os.Exit(1)
	}
	doc, err := transitivemasterreview.Build(frontierBytes, reviewBytes, transitivemasterreview.Options{
		MaxExternalMasters:      *maxExternalMasters,
		MaxFrontierMasters:      *maxFrontierMasters,
		MaxMasterReferences:     *maxMasterReferences,
		MaxReviewRationaleBytes: *maxReviewRationaleBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "transitive master review failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(doc); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event128 transitive master disposition")
		os.Exit(1)
	}
}
