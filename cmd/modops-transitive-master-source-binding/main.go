package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/transitivemastersourcebinding"
)

func main() {
	requirementsPath := flag.String("requirements", "", "path to Event129 transitive master requirements JSON")
	reviewPath := flag.String("review", "", "path to Event130 transitive master source review JSON")
	maxTransitiveMasters := flag.Int("max-transitive-masters", 0, "maximum distinct transitive masters allowed")
	maxMasterReferences := flag.Int("max-master-references", 0, "maximum transitive master references allowed")
	maxSourceBytes := flag.Int64("max-source-bytes", 0, "maximum bytes allowed for one reviewed staged source")
	maxTotalBoundBytes := flag.Int64("max-total-bound-bytes", 0, "maximum bytes allowed across all reviewed staged sources")
	maxRationaleBytes := flag.Int("max-rationale-bytes", 0, "maximum UTF-8 bytes allowed for one review rationale")
	flag.Parse()

	if *requirementsPath == "" || *reviewPath == "" || *maxTransitiveMasters <= 0 || *maxMasterReferences <= 0 || *maxSourceBytes <= 0 || *maxTotalBoundBytes <= 0 || *maxRationaleBytes <= 0 {
		fmt.Fprintln(os.Stderr, "requirements, review, and all verification limits are required")
		os.Exit(2)
	}

	requirementsBytes, err := jsonx.ReadFileBytes(*requirementsPath, 16<<20)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event129 transitive master requirements")
		os.Exit(1)
	}
	reviewBytes, err := jsonx.ReadFileBytes(*reviewPath, 16<<20)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event130 transitive master source review")
		os.Exit(1)
	}

	document, err := transitivemastersourcebinding.Build(requirementsBytes, reviewBytes, transitivemastersourcebinding.Options{
		MaxTransitiveMasters: *maxTransitiveMasters,
		MaxMasterReferences:  *maxMasterReferences,
		MaxSourceBytes:       *maxSourceBytes,
		MaxTotalBoundBytes:   *maxTotalBoundBytes,
		MaxRationaleBytes:    *maxRationaleBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "transitive master source binding failed: %v\n", err)
		os.Exit(1)
	}

	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(document); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event130 transitive master source binding")
		os.Exit(1)
	}
}
