package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
)

func main() {
	verificationPath := flag.String("source-verification", "", "path to Event126 external master source verification JSON")
	stagingRoot := flag.String("staging-root", "", "existing isolated staging root")
	maxExternalMasters := flag.Int("max-external-masters", 0, "maximum verified external masters")
	maxMasterBytes := flag.Int64("max-master-bytes", 0, "maximum bytes for one external master")
	maxTotalMasterBytes := flag.Int64("max-total-master-bytes", 0, "maximum bytes across external masters")
	maxTES4HeaderBytes := flag.Int64("max-tes4-header-bytes", 0, "maximum TES4 header bytes parsed per master")
	maxMastersPerPlugin := flag.Int("max-masters-per-plugin", 0, "maximum MAST references per external master")
	maxFrontierMasters := flag.Int("max-frontier-masters", 0, "maximum distinct unresolved transitive masters")
	maxMasterReferences := flag.Int("max-master-references", 0, "maximum aggregate MAST references")
	flag.Parse()

	if *verificationPath == "" || *stagingRoot == "" {
		fmt.Fprintln(os.Stderr, "source-verification and staging-root are required")
		os.Exit(2)
	}
	data, err := os.ReadFile(*verificationPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event126 source verification")
		os.Exit(1)
	}
	doc, err := externalmasterdependencyfrontier.Inspect(data, externalmasterdependencyfrontier.Options{
		StagingRoot: *stagingRoot, MaxExternalMasters: *maxExternalMasters, MaxMasterBytes: *maxMasterBytes,
		MaxTotalMasterBytes: *maxTotalMasterBytes, MaxTES4HeaderBytes: *maxTES4HeaderBytes,
		MaxMastersPerPlugin: *maxMastersPerPlugin, MaxFrontierMasters: *maxFrontierMasters, MaxMasterReferences: *maxMasterReferences,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "external master dependency frontier failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(doc); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event127 dependency frontier")
		os.Exit(1)
	}
}
