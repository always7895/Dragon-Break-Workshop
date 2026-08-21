package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/materializedaudit"
)

func main() {
	transcriptPath := flag.String("execution-transcript", "", "path to Event117 execution transcript JSON")
	sealPath := flag.String("materialized-destination-seal", "", "path to Event120 materialized destination seal JSON")
	destinationRoot := flag.String("destination-root", "", "existing isolated development materialization destination")
	destinationID := flag.String("destination-id", "", "opaque Event116+ destination identity")
	maxFileCount := flag.Int("max-file-count", 0, "maximum materialized regular-file count")
	maxDirectoryCount := flag.Int("max-directory-count", 0, "maximum materialized directory count")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes for any materialized file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum aggregate materialized bytes")
	flag.Parse()

	if *transcriptPath == "" || *sealPath == "" || *destinationRoot == "" || *destinationID == "" || *maxFileCount <= 0 || *maxDirectoryCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "execution-transcript, materialized-destination-seal, destination-root, destination-id, and all verification limits are required")
		os.Exit(2)
	}
	transcriptBytes, err := os.ReadFile(*transcriptPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event117 execution transcript")
		os.Exit(1)
	}
	sealBytes, err := os.ReadFile(*sealPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event120 materialized destination seal")
		os.Exit(1)
	}
	audit, err := materializedaudit.Inspect(transcriptBytes, sealBytes, materializedaudit.Options{
		DestinationRoot:   *destinationRoot,
		DestinationID:     *destinationID,
		MaxFileCount:      *maxFileCount,
		MaxDirectoryCount: *maxDirectoryCount,
		MaxFileBytes:      *maxFileBytes,
		MaxTotalBytes:     *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "materialized runtime surface audit failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(audit); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event121 runtime surface audit")
		os.Exit(1)
	}
}
