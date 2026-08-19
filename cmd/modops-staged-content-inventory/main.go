package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/stagedcontent"
)

func main() {
	sealPath := flag.String("staging-tree-seal", "", "path to Event107 staging tree seal JSON")
	stagingRoot := flag.String("staging-root", "", "existing isolated Event106 staging root")
	maxFileCount := flag.Int("max-file-count", 0, "maximum staged regular-file count allowed during inventory")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes allowed for any one staged file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum bytes allowed across the staged tree")
	flag.Parse()

	if *sealPath == "" || *stagingRoot == "" || *maxFileCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "staging-tree-seal, staging-root, and all inventory limits are required")
		os.Exit(2)
	}
	sealBytes, err := os.ReadFile(*sealPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event107 staging tree seal")
		os.Exit(1)
	}
	inventory, err := stagedcontent.Build(sealBytes, stagedcontent.Options{
		StagingRoot:   *stagingRoot,
		MaxFileCount:  *maxFileCount,
		MaxFileBytes:  *maxFileBytes,
		MaxTotalBytes: *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "staged content inventory failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(inventory); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event108 staged content inventory")
		os.Exit(1)
	}
}
