package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/externalmastersourceverify"
	"skyrimmodops/supervisor/internal/jsonx"
)

func main() {
	bindingPath := flag.String("binding", "", "path to Event125 external master source binding JSON")
	stagingRoot := flag.String("staging-root", "", "absolute path to the existing isolated staging root")
	maxExternalMasters := flag.Int("max-external-masters", 0, "maximum distinct external masters allowed")
	maxMasterReferences := flag.Int("max-master-references", 0, "maximum external master references allowed")
	maxSourceBytes := flag.Int64("max-source-bytes", 0, "maximum bytes allowed for one staged external master source")
	maxTotalVerifiedBytes := flag.Int64("max-total-verified-bytes", 0, "maximum bytes allowed across verified staged external master sources")
	flag.Parse()

	if *bindingPath == "" || *stagingRoot == "" || *maxExternalMasters <= 0 || *maxMasterReferences <= 0 || *maxSourceBytes <= 0 || *maxTotalVerifiedBytes <= 0 {
		fmt.Fprintln(os.Stderr, "binding, staging-root, and all verification limits are required")
		os.Exit(2)
	}

	bindingBytes, err := jsonx.ReadFileBytes(*bindingPath, 16<<20)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event125 external master source binding")
		os.Exit(1)
	}

	document, err := externalmastersourceverify.Verify(bindingBytes, externalmastersourceverify.Options{
		StagingRoot:           *stagingRoot,
		MaxExternalMasters:    *maxExternalMasters,
		MaxMasterReferences:   *maxMasterReferences,
		MaxSourceBytes:        *maxSourceBytes,
		MaxTotalVerifiedBytes: *maxTotalVerifiedBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "external master source verification failed: %v\n", err)
		os.Exit(1)
	}

	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(document); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event126 external master source verification")
		os.Exit(1)
	}
}
