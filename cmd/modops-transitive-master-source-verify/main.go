package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/transitivemastersourceverify"
)

func main() {
	bindingPath := flag.String("binding", "", "path to Event130 transitive master source binding JSON")
	stagingRoot := flag.String("staging-root", "", "absolute path to the existing isolated staging root")
	maxTransitiveMasters := flag.Int("max-transitive-masters", 0, "maximum distinct transitive masters allowed")
	maxMasterReferences := flag.Int("max-master-references", 0, "maximum transitive master references allowed")
	maxSourceBytes := flag.Int64("max-source-bytes", 0, "maximum bytes allowed for one staged transitive master source")
	maxTotalVerifiedBytes := flag.Int64("max-total-verified-bytes", 0, "maximum bytes allowed across verified staged transitive master sources")
	flag.Parse()

	if *bindingPath == "" || *stagingRoot == "" || *maxTransitiveMasters <= 0 || *maxMasterReferences <= 0 || *maxSourceBytes <= 0 || *maxTotalVerifiedBytes <= 0 {
		fmt.Fprintln(os.Stderr, "binding, staging-root, and all verification limits are required")
		os.Exit(2)
	}
	bindingBytes, err := jsonx.ReadFileBytes(*bindingPath, 16<<20)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event130 transitive master source binding")
		os.Exit(1)
	}
	document, err := transitivemastersourceverify.Verify(bindingBytes, transitivemastersourceverify.Options{StagingRoot: *stagingRoot, MaxTransitiveMasters: *maxTransitiveMasters, MaxMasterReferences: *maxMasterReferences, MaxSourceBytes: *maxSourceBytes, MaxTotalVerifiedBytes: *maxTotalVerifiedBytes})
	if err != nil {
		fmt.Fprintf(os.Stderr, "transitive master source verification failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(document); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event131 transitive master source verification")
		os.Exit(1)
	}
}
