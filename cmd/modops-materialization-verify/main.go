package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/materializationverify"
)

func main() {
	transcriptPath := flag.String("execution-transcript", "", "path to Event117 exclusive creation transcript JSON")
	preflightPath := flag.String("replay-preflight", "", "path to Event118 transaction replay preflight JSON")
	receiptPath := flag.String("materialization-receipt", "", "path to Event119 exclusive materialization receipt JSON")
	destinationRoot := flag.String("destination-root", "", "existing isolated Event119 development destination root")
	destinationID := flag.String("destination-id", "", "opaque Event119 destination identity")
	maxFileCount := flag.Int("max-file-count", 0, "maximum materialized regular-file count allowed during verification")
	maxDirectoryCount := flag.Int("max-directory-count", 0, "maximum materialized directory count allowed during verification")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes allowed for any one materialized file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum bytes allowed across the materialized destination tree")
	flag.Parse()

	if *transcriptPath == "" || *preflightPath == "" || *receiptPath == "" || *destinationRoot == "" || *destinationID == "" || *maxFileCount <= 0 || *maxDirectoryCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "execution-transcript, replay-preflight, materialization-receipt, destination-root, destination-id, and all verification limits are required")
		os.Exit(2)
	}
	transcriptBytes, err := os.ReadFile(*transcriptPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event117 execution transcript")
		os.Exit(1)
	}
	preflightBytes, err := os.ReadFile(*preflightPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event118 replay preflight")
		os.Exit(1)
	}
	receiptBytes, err := os.ReadFile(*receiptPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event119 materialization receipt")
		os.Exit(1)
	}
	seal, err := materializationverify.Verify(transcriptBytes, preflightBytes, receiptBytes, materializationverify.Options{
		DestinationRoot:   *destinationRoot,
		DestinationID:     *destinationID,
		MaxFileCount:      *maxFileCount,
		MaxDirectoryCount: *maxDirectoryCount,
		MaxFileBytes:      *maxFileBytes,
		MaxTotalBytes:     *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "materialized destination verification failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(seal); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event120 materialized destination seal")
		os.Exit(1)
	}
}
