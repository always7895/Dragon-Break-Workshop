package main

import (
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/secretscan"
)

func main() {
	root := flag.String("root", ".", "repository root to scan")
	flag.Parse()

	result, err := secretscan.ScanRoot(*root)
	if err != nil {
		fmt.Fprintf(os.Stderr, "SECRET_SCAN=ERROR error=%q\n", err)
		os.Exit(2)
	}
	if len(result.Findings) != 0 {
		for _, finding := range result.Findings {
			if finding.Line > 0 {
				fmt.Fprintf(os.Stderr, "SECRET_SCAN_FINDING path=%q line=%d rule=%s\n", finding.Path, finding.Line, finding.Rule)
			} else {
				fmt.Fprintf(os.Stderr, "SECRET_SCAN_FINDING path=%q rule=%s\n", finding.Path, finding.Rule)
			}
		}
		fmt.Fprintf(os.Stderr, "SECRET_SCAN=FAIL scanned_files=%d findings=%d\n", result.ScannedFiles, len(result.Findings))
		os.Exit(1)
	}
	fmt.Printf("SECRET_SCAN=PASS scanned_files=%d findings=0\n", result.ScannedFiles)
}
