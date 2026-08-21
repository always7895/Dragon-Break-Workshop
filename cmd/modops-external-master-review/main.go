package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/externalmasterreview"
)

func main() {
	surfacePath := flag.String("dependency-surface", "", "path to Event122 plugin dependency surface JSON")
	reviewPath := flag.String("review", "", "path to Event123 external master review JSON")
	maxPluginCount := flag.Int("max-plugin-count", 0, "maximum plugin records accepted from Event122")
	maxMasterReferences := flag.Int("max-master-references", 0, "maximum total master references accepted from Event122")
	maxDistinctExternalMasters := flag.Int("max-distinct-external-masters", 0, "maximum distinct external masters accepted")
	maxReviewRationaleBytes := flag.Int("max-review-rationale-bytes", 0, "maximum UTF-8 bytes allowed in any review rationale")
	flag.Parse()

	if *surfacePath == "" || *reviewPath == "" || *maxPluginCount <= 0 || *maxMasterReferences <= 0 || *maxDistinctExternalMasters <= 0 || *maxReviewRationaleBytes <= 0 {
		fmt.Fprintln(os.Stderr, "dependency-surface, review, and all verification limits are required")
		os.Exit(2)
	}
	surfaceBytes, err := os.ReadFile(*surfacePath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event122 plugin dependency surface")
		os.Exit(1)
	}
	reviewBytes, err := os.ReadFile(*reviewPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event123 external master review")
		os.Exit(1)
	}
	doc, err := externalmasterreview.Build(surfaceBytes, reviewBytes, externalmasterreview.Options{
		MaxPluginCount:             *maxPluginCount,
		MaxMasterReferences:        *maxMasterReferences,
		MaxDistinctExternalMasters: *maxDistinctExternalMasters,
		MaxReviewRationaleBytes:    *maxReviewRationaleBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "external master review failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(doc); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event123 external master disposition")
		os.Exit(1)
	}
}
