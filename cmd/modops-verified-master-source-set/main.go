package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/verifiedmastersourceset"
)

func main() {
	externalVerificationPath := flag.String("external-verification", "", "path to Event126 external master source verification JSON")
	frontierPath := flag.String("dependency-frontier", "", "path to Event127 external master dependency frontier JSON")
	transitiveVerificationPath := flag.String("transitive-verification", "", "path to Event131 transitive master source verification JSON")
	maxVerifiedMasters := flag.Int("max-verified-masters", 0, "maximum combined verified external masters allowed")
	maxMasterReferences := flag.Int("max-master-references", 0, "maximum combined master references allowed")
	maxTotalVerifiedBytes := flag.Int64("max-total-verified-bytes", 0, "maximum bytes across the combined verified source set")
	flag.Parse()

	if *externalVerificationPath == "" || *frontierPath == "" || *transitiveVerificationPath == "" || *maxVerifiedMasters <= 0 || *maxMasterReferences <= 0 || *maxTotalVerifiedBytes <= 0 {
		fmt.Fprintln(os.Stderr, "external-verification, dependency-frontier, transitive-verification, and all limits are required")
		os.Exit(2)
	}
	externalBytes, err := os.ReadFile(*externalVerificationPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event126 external master source verification")
		os.Exit(1)
	}
	frontierBytes, err := os.ReadFile(*frontierPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event127 dependency frontier")
		os.Exit(1)
	}
	transitiveBytes, err := os.ReadFile(*transitiveVerificationPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event131 transitive master source verification")
		os.Exit(1)
	}
	document, err := verifiedmastersourceset.Build(externalBytes, frontierBytes, transitiveBytes, verifiedmastersourceset.Options{MaxVerifiedMasters: *maxVerifiedMasters, MaxMasterReferences: *maxMasterReferences, MaxTotalVerifiedBytes: *maxTotalVerifiedBytes})
	if err != nil {
		fmt.Fprintf(os.Stderr, "verified master source set failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(document); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event132 verified master source set")
		os.Exit(1)
	}
}
