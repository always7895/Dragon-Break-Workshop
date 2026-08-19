package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/stagingverify"
)

func main() {
	receiptPath := flag.String("extraction-receipt", "", "path to Event106 staging extraction receipt JSON")
	stagingRoot := flag.String("staging-root", "", "existing isolated Event106 staging root")
	maxFileCount := flag.Int("max-file-count", 0, "maximum staged regular-file count allowed during verification")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes allowed for any one staged file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum bytes allowed across the staged tree")
	flag.Parse()

	if *receiptPath == "" || *stagingRoot == "" || *maxFileCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "extraction-receipt, staging-root, and all verification limits are required")
		os.Exit(2)
	}
	receiptBytes, err := os.ReadFile(*receiptPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event106 staging extraction receipt")
		os.Exit(1)
	}
	seal, err := stagingverify.Verify(receiptBytes, stagingverify.Options{
		StagingRoot:   *stagingRoot,
		MaxFileCount:  *maxFileCount,
		MaxFileBytes:  *maxFileBytes,
		MaxTotalBytes: *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "staging verification failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(seal); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event107 staging tree seal")
		os.Exit(1)
	}
}
