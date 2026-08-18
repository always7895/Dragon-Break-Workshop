package main

import (
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/utf16secretscan"
)

func main() {
	root := flag.String("root", ".", "repository root to scan for UTF-16 credential material")
	flag.Parse()

	result, err := utf16secretscan.ScanRoot(*root)
	if err != nil {
		fmt.Fprintf(os.Stderr, "UTF16_SECRET_SCAN=ERROR error=%q\n", err)
		os.Exit(2)
	}
	if len(result.Findings) != 0 {
		for _, finding := range result.Findings {
			fmt.Fprintf(os.Stderr, "UTF16_SECRET_SCAN_FINDING path=%q line=%d rule=%s\n", finding.Path, finding.Line, finding.Rule)
		}
		fmt.Fprintf(os.Stderr, "UTF16_SECRET_SCAN=FAIL scanned_utf16_files=%d findings=%d\n", result.ScannedFiles, len(result.Findings))
		os.Exit(1)
	}
	fmt.Printf("UTF16_SECRET_SCAN=PASS scanned_utf16_files=%d findings=0\n", result.ScannedFiles)
}
